import io
import os
import getpass
from contextlib import contextmanager
from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
import pandas as pd
from dotenv import load_dotenv
from .schema import metadata, T
from .services import (AccessService, ImportService, DatasetService, AnalysisService,
                       ReportService, rows, get, add, password_hash, audit)

load_dotenv()


def make_app(engine):
    app = FastAPI(title='Juvenile Risk IS — ЛР5')
    @contextmanager
    def transaction(token=None, roles=()):
        try:
            with engine.begin() as db:
                user = AccessService(db).authorize(token,*roles) if token is not None else None
                yield db,user
        except PermissionError as e: raise HTTPException(403,str(e)) from e
        except (ValueError, KeyError, TypeError, IntegrityError) as e: raise HTTPException(400,'Некорректные данные или конфликт ограничений') from e
    class Login(BaseModel):
        login: str
        password: str
    class User(BaseModel):
        login: str
        password: str
        role: str
    class Catalog(BaseModel):
        code: str = ''
        name: str = ''
        unit: str = ''
        kind: str = ''
        title: str = ''
        url: str = ''
    class Import(BaseModel):
        source_id: int
        file_name: str
        records: list[dict]
    class Dataset(BaseModel):
        name: str
        batches: list[int]
        features: list[int]
        target: int
    class Analysis(BaseModel):
        dataset_id: int
        model_id: int
        cutoff_year: int
    @app.get('/health')
    def health(): return {'status':'ok'}
    @app.post('/login')
    def login(body: Login):
        try:
            with engine.begin() as db: return {'token':AccessService(db).login(body.login,body.password)}
        except (ValueError,PermissionError): raise HTTPException(401,'Неверные учётные данные')
    @app.post('/logout')
    def logout(x_token: str=Header(...)):
        with transaction(x_token,('analyst','viewer','admin')) as (db,user): AccessService(db).logout(x_token)
        return {'status':'ok'}
    @app.post('/users')
    def user(body: User,x_token: str=Header(...)):
        with transaction(x_token,('admin',)) as (db,actor):
            if len(body.password)<12 or not body.login.strip(): raise ValueError('Требуется логин и пароль от 12 символов')
            uid=add(db,'users',login=body.login.lower(),password_hash=password_hash(body.password),role_id=get(db,'roles',code=body.role)['id'])
            audit(db,actor,'user_created',user_id=uid)
            return {'user_id':uid}
    @app.post('/catalog/{name}')
    def catalog(name: str,body: Catalog,x_token: str=Header(...)):
        with transaction(x_token,('analyst','admin')) as (db,user):
            fields={'sources':('title','url'),'regions':('code','name'),'indicators':('code','name','unit','kind')}.get(name)
            if fields is None or any(not getattr(body,k).strip() for k in fields): raise ValueError('Поля справочника')
            i=add(db,name,**{k:getattr(body,k) for k in fields}); audit(db,user,'catalog',table=name,id=i)
            return {'id':i}
    @app.get('/catalog/{name}')
    def catalog_read(name: str,x_token: str=Header(...)):
        with transaction(x_token,('analyst','viewer','admin')) as (db,user):
            if name not in ('sources','regions','indicators','model_specs','imports','datasets','analysis_runs'): raise ValueError('Недоступный справочник')
            return rows(db,name)
    @app.post('/imports')
    def imports(body: Import,x_token: str=Header(...)):
        with transaction(x_token,('analyst',)) as (db,user): return ImportService(db).run(user,body.source_id,body.file_name,body.records)
    @app.post('/imports/file')
    def import_file(source_id: int,file_name: str,body: dict,x_token: str=Header(...)):
        # Base64 in JSON: avoids an additional multipart dependency.
        import base64, binascii
        with transaction(x_token,('analyst',)) as (db,user):
            try:
                raw=base64.b64decode(body['content'],validate=True)
                if len(raw)>5*1024*1024: raise ValueError('Файл больше 5 МБ')
                if file_name.lower().endswith('.csv'): df=pd.read_csv(io.BytesIO(raw),dtype={'region':str,'indicator':str})
                elif file_name.lower().endswith('.xlsx'): df=pd.read_excel(io.BytesIO(raw),dtype={'region':str,'indicator':str})
                else: raise ValueError('Формат файла')
                return ImportService(db).run(user,source_id,file_name,df.to_dict('records'))
            except (binascii.Error, OSError, KeyError, ValueError, ImportError) as e: raise ValueError('Ошибка импорта') from e
    @app.post('/datasets')
    def datasets(body: Dataset,x_token: str=Header(...)):
        with transaction(x_token,('analyst',)) as (db,user): return DatasetService(db).run(user,**body.model_dump())
    @app.post('/analysis')
    def analysis(body: Analysis,x_token: str=Header(...)):
        with transaction(x_token,('analyst',)) as (db,user): return AnalysisService(db).run(user,**body.model_dump())
    @app.get('/reports/{run_id}')
    def report(run_id: int,region_id: int|None=None,year: int|None=None,x_token: str=Header(...)):
        with transaction(x_token,('analyst','viewer')) as (db,user): return ReportService(db).view(run_id,region_id,year)
    @app.get('/reports/{run_id}/xlsx')
    def export(run_id: int,region_id: int|None=None,year: int|None=None,x_token: str=Header(...)):
        with transaction(x_token,('analyst','viewer')) as (db,user):
            content=ReportService(db).export(user,run_id,region_id,year)
        return Response(content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename=run-{run_id}.xlsx'})
    return app


def initialize(engine, password):
    if len(password)<12: raise ValueError('Пароль от 12 символов')
    metadata.create_all(engine)
    with engine.begin() as db:
        if rows(db,'roles'): raise ValueError('База уже инициализирована')
        for code,label in [('analyst','Специалист-аналитик'),('viewer','Специалист профильной организации'),('admin','Администратор')]: add(db,'roles',code=code,label=label)
        add(db,'users',login='admin',password_hash=password_hash(password),role_id=get(db,'roles',code='admin')['id'])
        add(db,'model_specs',code='ridge',params={'alpha':1.0})
        add(db,'model_specs',code='mlp',params={'hidden_layer_sizes':[8],'solver':'lbfgs','random_state':42,'max_iter':1000})


engine=create_engine(os.getenv('DATABASE_URL','sqlite:///lab5-local.db'))
app=make_app(engine)
if __name__=='__main__':
    import sys
    if sys.argv[1:]==['init']: initialize(engine,getpass.getpass('Пароль администратора: '))
