import io
import base64
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from lab5.main import initialize,make_app

@pytest.fixture(scope='module')
def env(tmp_path_factory):
    engine=create_engine('sqlite:///'+str(tmp_path_factory.mktemp('db')/'test.db'))
    initialize(engine,'test-admin-1234'); c=TestClient(make_app(engine))
    def login(name,pwd):
        r=c.post('/login',json={'login':name,'password':pwd}); assert r.status_code==200
        return {'x-token':r.json()['token']}
    a=login('admin','test-admin-1234')
    for name,role in [('analyst','analyst'),('viewer','viewer')]: assert c.post('/users',headers=a,json={'login':name,'password':'test-user-1234','role':role}).status_code==200
    h=login('analyst','test-user-1234'); v=login('viewer','test-user-1234')
    def catalog(name,body):
        r=c.post('/catalog/'+name,headers=h,json=body); assert r.status_code==200,r.text
        return r.json()['id']
    source=catalog('sources',{'title':'Учебные данные','url':'https://example.org/synthetic'})
    for k in range(3): catalog('regions',{'code':f'R{k}','name':f'Условный регион {k}'})
    features=[catalog('indicators',{'code':k,'name':k,'unit':'условная единица','kind':'factor'}) for k in ('income','unemployment')]
    target=catalog('indicators',{'code':'rate','name':'Условный показатель','unit':'на 100 тыс.','kind':'outcome'})
    data=[{'region':f'R{k}','year':y,'indicator':i,'value':value} for k in range(3) for y in range(2019,2024) for i,value in [('income',20+k*2+y-2019),('unemployment',5+k+(y-2019)*0.3),('rate',10+k*1.5+(y-2019)*0.8)]]
    payload={'source_id':source,'file_name':'demo.csv','records':data}
    r=c.post('/imports',headers=h,json=payload); assert r.status_code==200,r.text
    batch=r.json()['import_id']; params={'name':'test','batches':[batch],'features':features,'target':target}
    r=c.post('/datasets',headers=h,json=params); assert r.status_code==200,r.text
    did=r.json()['dataset_id']; models=c.get('/catalog/model_specs',headers=h).json(); ridge=next(m['id'] for m in models if m['code']=='ridge'); mlp=next(m['id'] for m in models if m['code']=='mlp')
    r=c.post('/analysis',headers=h,json={'dataset_id':did,'model_id':ridge,'cutoff_year':2021}); assert r.status_code==200,r.text
    return c,h,v,payload,params,did,r.json()['run_id'],ridge,mlp

def test_login(env):
    c,*_=env; assert c.post('/login',json={'login':'admin','password':'wrong'}).status_code==401

def test_role(env):
    c,h,v,p,*_=env; assert c.post('/imports',headers=v,json=p).status_code==403

def test_duplicate(env):
    c,h,v,p,*_=env; assert c.post('/imports',headers=h,json=p|{'records':[p['records'][0]]*2}).status_code==400

def test_invalid_value(env):
    c,h,v,p,*_=env; assert c.post('/imports',headers=h,json=p|{'records':[p['records'][0]|{'year':2020.5}]}).status_code==400

def test_csv(env):
    c,h,v,p,*_=env; raw=pd.DataFrame(p['records']).to_csv(index=False).encode(); r=c.post('/imports/file',params={'source_id':p['source_id'],'file_name':'demo.csv'},headers=h,json={'content':base64.b64encode(raw).decode()}); assert r.status_code==200 and r.json()['row_count']==45

def test_missing(env):
    c,h,v,p,params,*_=env; r=c.post('/imports',headers=h,json=p|{'records':p['records'][:-1]}); b=r.json()['import_id']; r=c.post('/datasets',headers=h,json=params|{'batches':[b]}); assert r.status_code==200 and r.json()['excluded']==1

def test_target(env):
    c,h,v,p,params,*_=env; assert c.post('/datasets',headers=h,json=params|{'features':[params['target']]}).status_code==400

def test_overlap(env):
    c,h,v,p,params,*_=env; b=c.post('/imports',headers=h,json=p).json()['import_id']; assert c.post('/datasets',headers=h,json=params|{'batches':params['batches']+[b]}).status_code==400

def test_temporal(env):
    c,h,v,p,params,did,rid,ridge,mlp=env; r=c.get(f'/reports/{rid}',headers=v).json(); assert {x['year'] for x in r['results']}=={2022,2023}; assert r['run']['metrics']['n_train']==9 and r['run']['metrics']['n_test']==6
    assert c.post('/analysis',headers=h,json={'dataset_id':did,'model_id':ridge,'cutoff_year':2023}).status_code==400

def test_mlp(env):
    c,h,v,p,params,did,rid,ridge,mlp=env; r=c.post('/analysis',headers=h,json={'dataset_id':did,'model_id':mlp,'cutoff_year':2021}); assert r.status_code==200,r.text

def test_export(env):
    c,h,v,p,params,did,rid,*_=env; r=c.get(f'/reports/{rid}/xlsx',params={'year':2022},headers=v); assert r.status_code==200 and len(pd.read_excel(io.BytesIO(r.content)))==3

def test_logout(env):
    c,*_=env; token=c.post('/login',json={'login':'viewer','password':'test-user-1234'}).json()['token']; h={'x-token':token}; assert c.post('/logout',headers=h).status_code==200; assert c.get('/catalog/regions',headers=h).status_code in (400,403)
