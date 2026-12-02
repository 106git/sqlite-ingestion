
CREATE TABLE IF NOT EXISTS research_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_runs(
 run_id TEXT PRIMARY KEY,started_at TEXT,finished_at TEXT,state TEXT,processed INTEGER,
 skipped INTEGER,failed INTEGER);
CREATE TABLE IF NOT EXISTS research_messages(
 message_key TEXT PRIMARY KEY,source_account TEXT,source_message_id TEXT,content_hash TEXT,
 input_hash TEXT,body_hash TEXT,index_extraction_id INTEGER,source_provenance TEXT,
 insight_count INTEGER,status TEXT,updated_at TEXT);
CREATE TABLE IF NOT EXISTS research_failures(
 run_id TEXT,message_key TEXT,error_type TEXT,PRIMARY KEY(run_id,message_key));
CREATE TABLE IF NOT EXISTS research_insights(
 insight_id TEXT PRIMARY KEY,message_key TEXT NOT NULL
 REFERENCES research_messages ON DELETE CASCADE,
 source_id TEXT,source_name TEXT,author TEXT,source_message_id TEXT,conversation_id TEXT,
 source_account TEXT,email_date TEXT,email_subject TEXT,
 content_hash TEXT,index_extraction_id INTEGER,
 source_provenance TEXT,source_attribution TEXT,body_hash TEXT,
 insight_type TEXT NOT NULL,topic TEXT,topics TEXT,subtopic TEXT,
 asset_class TEXT,ticker TEXT,"index" TEXT,ETF TEXT,indicator TEXT,strategy TEXT,
 insight_summary TEXT,evidence_text TEXT,source_field TEXT,span_start INTEGER,span_end INTEGER,
 numeric_value REAL,numeric_unit TEXT,threshold_operator TEXT,thresholds TEXT,
 condition TEXT,action_or_implication TEXT,invalidation TEXT,time_horizon TEXT,
 confidence TEXT,epistemic_status TEXT,research_value TEXT,
 risk_flag INTEGER,entry_flag INTEGER,exit_flag INTEGER,historical_flag INTEGER);
CREATE INDEX IF NOT EXISTS research_source_date ON research_insights(source_id,email_date);
CREATE INDEX IF NOT EXISTS research_message ON research_insights(message_key);
CREATE TABLE IF NOT EXISTS research_thresholds(
 insight_id TEXT REFERENCES research_insights ON DELETE CASCADE,ordinal INTEGER,
 indicator TEXT,operator TEXT,value REAL,upper_value REAL,unit TEXT,evidence_text TEXT,
 PRIMARY KEY(insight_id,ordinal));
CREATE INDEX IF NOT EXISTS threshold_indicator ON research_thresholds(indicator);
CREATE VIRTUAL TABLE IF NOT EXISTS insight_fts USING fts5(
 insight_id UNINDEXED,insight_summary,evidence_text,terms,tokenize='unicode61');
CREATE TABLE IF NOT EXISTS frameworks(
 framework_name TEXT PRIMARY KEY,description TEXT,sources TEXT,occurrence_count INTEGER,
 first_seen TEXT,last_seen TEXT,supporting_message_ids TEXT,supporting_insights TEXT);
CREATE TABLE IF NOT EXISTS cross_source_topics(
 topic_id TEXT PRIMARY KEY,concept TEXT,supporting_sources TEXT,supporting_insights TEXT,
 differences TEXT,date_range TEXT,analysis_status TEXT);
CREATE TABLE IF NOT EXISTS contradictions(
 contradiction_id TEXT PRIMARY KEY,concept TEXT,supporting_insights TEXT,
 supporting_sources TEXT,date_range TEXT,differences TEXT,status TEXT);
