import io
import math
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
from sqlalchemy import select
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from .schema import T


def rows(db, name, **where):
    t = T[name]
    q = select(t)
    for key, value in where.items(): q = q.where(t.c[key] == value)
    return [dict(r) for r in db.execute(q).mappings()]


def get(db, name, **where):
    result = rows(db, name, **where)
    if len(result) != 1: raise ValueError(f'{name}: запись не найдена или неоднозначна')
    return result[0]


def add(db, table_name, **data):
    return db.execute(T[table_name].insert().values(**data)).inserted_primary_key[0]


def audit(db, user, event, **details):
    add(db, 'audit_events', user_id=user, event=event, details=details)


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ':' + hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600_000).hex()


def token_hash(token): return hashlib.sha256(token.encode()).hexdigest()


class AccessService:
    def __init__(self, db): self.db = db
    def login(self, login, password):
        user = get(self.db, 'users', login=login.lower())
        if user['blocked'] or not secrets.compare_digest(user['password_hash'], password_hash(password,user['password_hash'].split(':')[0])):
            raise PermissionError('Неверные учётные данные')
        token = secrets.token_urlsafe(32)
        add(self.db,'sessions',user_id=user['id'],token_hash=token_hash(token),expires_at=datetime.now(timezone.utc)+timedelta(hours=8))
        return token
    def authorize(self, token, *roles):
        session = get(self.db,'sessions',token_hash=token_hash(token))
        user = get(self.db,'users',id=session['user_id'])
        expiry = session['expires_at']
        if expiry.tzinfo is None: expiry = expiry.replace(tzinfo=timezone.utc)
        if user['blocked'] or expiry <= datetime.now(timezone.utc) or get(self.db,'roles',id=user['role_id'])['code'] not in roles:
            raise PermissionError('Недостаточно прав или сессия завершена')
        return user['id']
    def logout(self, token):
        self.db.execute(T['sessions'].delete().where(T['sessions'].c.token_hash==token_hash(token)))


class ImportService:
    def __init__(self, db): self.db = db
    def run(self, user, source_id, file_name, records):
        get(self.db,'sources',id=source_id)
        if not records: raise ValueError('Пустой набор')
        seen=set(); validated=[]
        for item in records:
            r=get(self.db,'regions',code=str(item['region']))
            i=get(self.db,'indicators',code=str(item['indicator']))
            y=float(item['year']); v=float(item['value'])
            if not math.isfinite(y) or not y.is_integer() or not 1900<=y<=2100 or not math.isfinite(v) or (i['kind']=='outcome' and v<0): raise ValueError('Некорректное значение')
            key=(r['id'],i['id'],int(y))
            if key in seen: raise ValueError('Дублирующееся наблюдение')
            seen.add(key); validated.append(dict(region_id=key[0],indicator_id=key[1],year=key[2],value=v))
        batch=add(self.db,'imports',source_id=source_id,user_id=user,file_name=file_name,row_count=len(validated))
        self.db.execute(T['observations'].insert(),[dict(import_id=batch,**r) for r in validated])
        audit(self.db,user,'import',batch=batch)
        return {'import_id':batch,'row_count':len(validated)}


class DatasetService:
    def __init__(self, db): self.db=db
    def run(self,user,name,batches,features,target):
        if not batches or not features or len(set(features))!=len(features) or target in features: raise ValueError('Проверьте параметры')
        for b in batches: get(self.db,'imports',id=b)
        if any(get(self.db,'indicators',id=i)['kind']!='factor' for i in features) or get(self.db,'indicators',id=target)['kind']!='outcome': raise ValueError('Несовместимые показатели')
        ids=set(features+[target]); groups={}
        t=T['observations']; q=select(t).where(t.c.import_id.in_(batches),t.c.indicator_id.in_(ids))
        for row in self.db.execute(q).mappings():
            g=groups.setdefault((row['region_id'],row['year']),{})
            if row['indicator_id'] in g: raise ValueError('Пересечение выбранных загрузок')
            g[row['indicator_id']]=row['id']
        complete=[g for g in groups.values() if set(g)==ids]
        if not complete: raise ValueError('Нет полных наблюдений')
        did=add(self.db,'datasets',user_id=user,name=name,config={'batches':batches,'features':features,'target':target},excluded_count=len(groups)-len(complete))
        self.db.execute(T['dataset_values'].insert(),[dict(dataset_id=did,observation_id=oid) for g in complete for oid in g.values()])
        audit(self.db,user,'dataset',dataset=did)
        return {'dataset_id':did,'complete':len(complete),'excluded':len(groups)-len(complete)}
    def frame(self,did):
        d=get(self.db,'datasets',id=did); o=T['observations']; dv=T['dataset_values']
        q=select(o.c.region_id,o.c.year,o.c.indicator_id,o.c.value).join(dv,dv.c.observation_id==o.c.id).where(dv.c.dataset_id==did)
        data=pd.DataFrame(self.db.execute(q).mappings().all())
        return d['config'],data.pivot(index=['region_id','year'],columns='indicator_id',values='value').reset_index()


class AnalysisService:
    def __init__(self,db): self.db=db
    def run(self,user,dataset_id,model_id,cutoff_year):
        cfg,df=DatasetService(self.db).frame(dataset_id); spec=get(self.db,'model_specs',id=model_id)
        features=cfg['features']; target=cfg['target']; train=df[df.year<=cutoff_year]; test=df[df.year>cutoff_year]
        if len(train)<max(6,len(features)+2) or len(test)<2 or train[target].nunique()<2 or test[target].nunique()<2: raise ValueError('Недостаточно данных для временной проверки')
        estimator=Ridge(**spec['params']) if spec['code']=='ridge' else MLPRegressor(**spec['params'])
        pipe=make_pipeline(StandardScaler(),estimator)
        pipe.fit(train[features].to_numpy(),train[target].to_numpy())
        pred=np.maximum(0,pipe.predict(test[features].to_numpy())); actual=test[target].to_numpy()
        if not np.isfinite(pred).all(): raise ValueError('Некорректный результат модели')
        metrics={'mae':float(mean_absolute_error(actual,pred)),'rmse':float(np.sqrt(mean_squared_error(actual,pred))),'r2':float(r2_score(actual,pred)),'n_train':len(train),'n_test':len(test)}
        rid=add(self.db,'analysis_runs',dataset_id=dataset_id,model_id=model_id,user_id=user,cutoff_year=cutoff_year,metrics=metrics)
        for i in features:
            c=train[i].corr(train[target]) if train[i].nunique()>1 else None
            add(self.db,'analysis_features',run_id=rid,indicator_id=i,correlation=float(c) if c is not None and math.isfinite(c) else None)
        for (_,r),p in zip(test.iterrows(),pred): add(self.db,'risk_results',run_id=rid,region_id=int(r.region_id),year=int(r.year),observed=float(r[target]),estimate=float(p))
        audit(self.db,user,'analysis',run=rid)
        return {'run_id':rid,'metrics':metrics}


class ReportService:
    def __init__(self,db): self.db=db
    def view(self,run_id,region_id=None,year=None):
        run=get(self.db,'analysis_runs',id=run_id); filters={'run_id':run_id}
        if region_id is not None: filters['region_id']=region_id
        if year is not None: filters['year']=year
        data=rows(self.db,'risk_results',**filters)
        for row in data: row['region']=get(self.db,'regions',id=row['region_id'])['name']
        return {'run':run,'target':get(self.db,'indicators',id=get(self.db,'datasets',id=run['dataset_id'])['config']['target'])['name'],'results':data,'features':rows(self.db,'analysis_features',run_id=run_id),'notice':'Оценка наблюдаемого территориального показателя, не индивидуальная вероятность; причинность не установлена.'}
    def export(self,user,run_id,region_id=None,year=None):
        report=self.view(run_id,region_id,year); out=io.BytesIO()
        with pd.ExcelWriter(out,engine='openpyxl') as writer:
            pd.DataFrame([{k:r[k] for k in ('region','year','observed','estimate')} for r in report['results']],columns=['region','year','observed','estimate']).to_excel(writer,index=False,sheet_name='Results')
            pd.DataFrame([report['run']['metrics']|{'target':report['target'],'notice':report['notice'],'run_id':run_id}]).to_excel(writer,index=False,sheet_name='Metrics')
        add(self.db,'reports',run_id=run_id,user_id=user,format='xlsx',filters={'region_id':region_id,'year':year})
        audit(self.db,user,'export',run=run_id)
        return out.getvalue()
