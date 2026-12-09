from sqlalchemy import (MetaData, Table, Column, Integer, String, Float, Boolean,
                        DateTime, JSON, ForeignKey, UniqueConstraint, CheckConstraint, func, Index, false)

metadata = MetaData()
T = {}

def table(name, *columns, checks=(), unique=()):
    T[name] = Table(name, metadata,
        Column('id', Integer, primary_key=True),
        Column('created_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
        *columns, *(CheckConstraint(c) for c in checks),
        *(UniqueConstraint(*u) for u in unique))
    return T[name]

def s(name, length, **kw): return Column(name, String(length), nullable=False, **kw)
def n(name, **kw): return Column(name, Integer, nullable=False, **kw)
def f(name, nullable=False): return Column(name, Float, nullable=nullable)
def j(name): return Column(name, JSON, nullable=False)
def fk(name, target, nullable=False): return Column(name, Integer, ForeignKey(target+'.id'), nullable=nullable)

table('roles', s('code',20,unique=True), s('label',100), checks=("code IN ('analyst','viewer','admin')",))
table('users', s('login',80,unique=True), s('password_hash',256), fk('role_id','roles'), Column('blocked',Boolean,nullable=False,server_default=false()))
table('sessions', fk('user_id','users'), s('token_hash',64,unique=True), Column('expires_at',DateTime(timezone=True),nullable=False))
table('audit_events', fk('user_id','users'), s('event',40), j('details'))
table('sources', s('title',250), s('url',2048,unique=True))
table('regions', s('code',20,unique=True), s('name',150))
table('indicators', s('code',40,unique=True), s('name',250), s('unit',80), s('kind',10), checks=("kind IN ('factor','outcome')",))
table('imports', fk('source_id','sources'), fk('user_id','users'), s('file_name',250), n('row_count'), checks=('row_count > 0',))
table('observations', fk('import_id','imports'), fk('region_id','regions'), fk('indicator_id','indicators'), n('year'), f('value'), checks=('year BETWEEN 1900 AND 2100',), unique=(('import_id','region_id','indicator_id','year'),))
table('datasets', fk('user_id','users'), s('name',150), j('config'), n('excluded_count'), checks=('excluded_count >= 0',))
table('dataset_values', fk('dataset_id','datasets'), fk('observation_id','observations'), unique=(('dataset_id','observation_id'),))
table('model_specs', s('code',20,unique=True), j('params'), checks=("code IN ('ridge','mlp')",))
table('analysis_runs', fk('dataset_id','datasets'), fk('model_id','model_specs'), fk('user_id','users'), n('cutoff_year'), j('metrics'))
table('analysis_features', fk('run_id','analysis_runs'), fk('indicator_id','indicators'), f('correlation',True), unique=(('run_id','indicator_id'),))
table('risk_results', fk('run_id','analysis_runs'), fk('region_id','regions'), n('year'), f('observed'), f('estimate'), checks=('observed >= 0','estimate >= 0'), unique=(('run_id','region_id','year'),))
table('reports', fk('run_id','analysis_runs'), fk('user_id','users'), s('format',10), j('filters'), checks=("format IN ('xlsx')",))
Index('ix_observations_region_year',T['observations'].c.region_id,T['observations'].c.year)
Index('ix_sessions_user',T['sessions'].c.user_id)
