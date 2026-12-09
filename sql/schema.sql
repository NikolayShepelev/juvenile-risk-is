CREATE TABLE indicators (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	code VARCHAR(40) NOT NULL, 
	name VARCHAR(250) NOT NULL, 
	unit VARCHAR(80) NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (kind IN ('factor','outcome')), 
	UNIQUE (code)
);

CREATE TABLE model_specs (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	params JSON NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (code IN ('ridge','mlp')), 
	UNIQUE (code)
);

CREATE TABLE regions (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);

CREATE TABLE roles (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	label VARCHAR(100) NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (code IN ('analyst','viewer','admin')), 
	UNIQUE (code)
);

CREATE TABLE sources (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	url VARCHAR(2048) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (url)
);

CREATE TABLE users (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	login VARCHAR(80) NOT NULL, 
	password_hash VARCHAR(256) NOT NULL, 
	role_id INTEGER NOT NULL, 
	blocked BOOLEAN DEFAULT false NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (login), 
	FOREIGN KEY(role_id) REFERENCES roles (id)
);

CREATE TABLE audit_events (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	user_id INTEGER NOT NULL, 
	event VARCHAR(40) NOT NULL, 
	details JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE datasets (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	user_id INTEGER NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	config JSON NOT NULL, 
	excluded_count INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (excluded_count >= 0), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE imports (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	source_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	file_name VARCHAR(250) NOT NULL, 
	row_count INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (row_count > 0), 
	FOREIGN KEY(source_id) REFERENCES sources (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE sessions (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (token_hash)
);

CREATE TABLE analysis_runs (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	dataset_id INTEGER NOT NULL, 
	model_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	cutoff_year INTEGER NOT NULL, 
	metrics JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(dataset_id) REFERENCES datasets (id), 
	FOREIGN KEY(model_id) REFERENCES model_specs (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE observations (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	import_id INTEGER NOT NULL, 
	region_id INTEGER NOT NULL, 
	indicator_id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	value FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (year BETWEEN 1900 AND 2100), 
	UNIQUE (import_id, region_id, indicator_id, year), 
	FOREIGN KEY(import_id) REFERENCES imports (id), 
	FOREIGN KEY(region_id) REFERENCES regions (id), 
	FOREIGN KEY(indicator_id) REFERENCES indicators (id)
);

CREATE TABLE analysis_features (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	run_id INTEGER NOT NULL, 
	indicator_id INTEGER NOT NULL, 
	correlation FLOAT, 
	PRIMARY KEY (id), 
	UNIQUE (run_id, indicator_id), 
	FOREIGN KEY(run_id) REFERENCES analysis_runs (id), 
	FOREIGN KEY(indicator_id) REFERENCES indicators (id)
);

CREATE TABLE dataset_values (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	dataset_id INTEGER NOT NULL, 
	observation_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (dataset_id, observation_id), 
	FOREIGN KEY(dataset_id) REFERENCES datasets (id), 
	FOREIGN KEY(observation_id) REFERENCES observations (id)
);

CREATE TABLE reports (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	run_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	format VARCHAR(10) NOT NULL, 
	filters JSON NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (format IN ('xlsx')), 
	FOREIGN KEY(run_id) REFERENCES analysis_runs (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE risk_results (
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	run_id INTEGER NOT NULL, 
	region_id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	observed FLOAT NOT NULL, 
	estimate FLOAT NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (observed >= 0), 
	CHECK (estimate >= 0), 
	UNIQUE (run_id, region_id, year), 
	FOREIGN KEY(run_id) REFERENCES analysis_runs (id), 
	FOREIGN KEY(region_id) REFERENCES regions (id)
);

CREATE INDEX ix_sessions_user ON sessions (user_id);
CREATE INDEX ix_observations_region_year ON observations (region_id, year);
