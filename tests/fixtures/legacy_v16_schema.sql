-- Schema of a V16 database from before the MHESI pilot, used to test that the migration keeps old data.
-- Rebuilt from models.py without the pilot tables and columns; the first copy was never committed (.gitignore had *.sql).

CREATE TABLE audit_logs (
	id INTEGER NOT NULL,
	user_id INTEGER,
	actor_email VARCHAR(255),
	action VARCHAR(255) NOT NULL,
	target_type VARCHAR(100),
	target_id VARCHAR(100),
	detail TEXT,
	created_at DATETIME,
	PRIMARY KEY (id)
);
CREATE TABLE domain_controls (
	control_id VARCHAR(40) NOT NULL,
	domain_slug VARCHAR(50) NOT NULL,
	title VARCHAR(255) NOT NULL,
	title_th VARCHAR(255),
	critical BOOLEAN NOT NULL,
	risk_level VARCHAR(20),
	pack_version VARCHAR(40),
	is_active BOOLEAN NOT NULL,
	PRIMARY KEY (control_id)
);
CREATE INDEX ix_domain_controls_domain_slug ON domain_controls (domain_slug);
CREATE TABLE domain_pack_versions (
	id INTEGER NOT NULL,
	slug VARCHAR(50) NOT NULL,
	pack_version VARCHAR(40) NOT NULL,
	content_hash VARCHAR(64) NOT NULL,
	payload_json TEXT NOT NULL,
	loaded_at DATETIME,
	PRIMARY KEY (id),
	CONSTRAINT uq_pack_version_hash UNIQUE (slug, content_hash)
);
CREATE INDEX ix_domain_pack_versions_slug ON domain_pack_versions (slug);
CREATE TABLE domain_profiles (
	slug VARCHAR(50) NOT NULL,
	title VARCHAR(150) NOT NULL,
	title_th VARCHAR(150) NOT NULL,
	icon VARCHAR(50),
	accent VARCHAR(20),
	display_order INTEGER NOT NULL,
	status VARCHAR(30) NOT NULL,
	pack_version VARCHAR(40) NOT NULL,
	content_hash VARCHAR(64) NOT NULL,
	payload_json TEXT NOT NULL,
	is_active BOOLEAN NOT NULL,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (slug)
);
CREATE TABLE domain_rubrics (
	rubric_id VARCHAR(40) NOT NULL,
	domain_slug VARCHAR(50) NOT NULL,
	version VARCHAR(20) NOT NULL,
	definition_json TEXT NOT NULL,
	PRIMARY KEY (rubric_id)
);
CREATE INDEX ix_domain_rubrics_domain_slug ON domain_rubrics (domain_slug);
CREATE TABLE evidence_requirements (
	requirement_id VARCHAR(60) NOT NULL,
	domain_slug VARCHAR(50) NOT NULL,
	title VARCHAR(255) NOT NULL,
	title_th VARCHAR(255),
	is_active BOOLEAN NOT NULL,
	PRIMARY KEY (requirement_id)
);
CREATE INDEX ix_evidence_requirements_domain_slug ON evidence_requirements (domain_slug);
CREATE TABLE regulatory_references (
	source_id VARCHAR(60) NOT NULL,
	title VARCHAR(500) NOT NULL,
	title_th VARCHAR(500),
	issuing_authority VARCHAR(255),
	jurisdiction VARCHAR(100),
	document_type VARCHAR(80),
	normative_class VARCHAR(40) NOT NULL,
	publication_date VARCHAR(20),
	effective_date VARCHAR(20),
	version VARCHAR(80),
	official_url VARCHAR(500),
	applicability_json TEXT,
	condition_th TEXT,
	domains_json TEXT,
	standard_code VARCHAR(100),
	verification_status VARCHAR(30) NOT NULL,
	verification_note TEXT,
	verified_by VARCHAR(255),
	verified_at DATETIME,
	registry_version VARCHAR(40),
	is_active BOOLEAN NOT NULL,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (source_id)
);
CREATE INDEX ix_regulatory_references_normative_class ON regulatory_references (normative_class);
CREATE INDEX ix_regulatory_references_standard_code ON regulatory_references (standard_code);
CREATE INDEX ix_regulatory_references_verification_status ON regulatory_references (verification_status);
CREATE TABLE standards (
	id INTEGER NOT NULL,
	code VARCHAR(100) NOT NULL,
	name VARCHAR(255) NOT NULL,
	description TEXT,
	source_type VARCHAR(50) NOT NULL,
	jurisdiction VARCHAR(100),
	publisher VARCHAR(255),
	reference_url VARCHAR(500),
	published_year INTEGER,
	status VARCHAR(120),
	is_enabled BOOLEAN NOT NULL,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	UNIQUE (code)
);
CREATE TABLE taxonomy_edges (
	id INTEGER NOT NULL,
	domain_slug VARCHAR(50) NOT NULL,
	src_id VARCHAR(80) NOT NULL,
	dst_id VARCHAR(80) NOT NULL,
	relation VARCHAR(40) NOT NULL,
	is_active BOOLEAN NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_taxonomy_edge UNIQUE (domain_slug, src_id, dst_id, relation)
);
CREATE INDEX ix_taxonomy_edges_domain_slug ON taxonomy_edges (domain_slug);
CREATE INDEX ix_taxonomy_edges_dst_id ON taxonomy_edges (dst_id);
CREATE INDEX ix_taxonomy_edges_relation ON taxonomy_edges (relation);
CREATE INDEX ix_taxonomy_edges_src_id ON taxonomy_edges (src_id);
CREATE TABLE taxonomy_nodes (
	node_id VARCHAR(80) NOT NULL,
	domain_slug VARCHAR(50) NOT NULL,
	node_type VARCHAR(30) NOT NULL,
	title VARCHAR(300) NOT NULL,
	title_th VARCHAR(300),
	attrs_json TEXT,
	pack_version VARCHAR(40),
	is_active BOOLEAN NOT NULL,
	PRIMARY KEY (node_id)
);
CREATE INDEX ix_taxonomy_nodes_domain_slug ON taxonomy_nodes (domain_slug);
CREATE INDEX ix_taxonomy_nodes_node_type ON taxonomy_nodes (node_type);
CREATE TABLE templates (
	id INTEGER NOT NULL,
	display_order INTEGER DEFAULT '0' NOT NULL,
	name VARCHAR(255) NOT NULL,
	description TEXT,
	prompt_structure TEXT NOT NULL,
	sections_json TEXT NOT NULL,
	applicable_framework_codes_json TEXT,
	pass_threshold FLOAT NOT NULL,
	is_enabled BOOLEAN NOT NULL,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	UNIQUE (name)
);
CREATE TABLE users (
	id INTEGER NOT NULL,
	full_name VARCHAR(255) NOT NULL,
	email VARCHAR(255) NOT NULL,
	organization VARCHAR(255),
	password_hash VARCHAR(255) NOT NULL,
	password_plain VARCHAR(255),
	role VARCHAR(20) NOT NULL,
	is_active BOOLEAN NOT NULL,
	auth_provider VARCHAR(30) NOT NULL,
	external_subject VARCHAR(255),
	thaid_reference_hash VARCHAR(64),
	last_login_at DATETIME,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	UNIQUE (email),
	UNIQUE (external_subject)
);
CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE UNIQUE INDEX ix_users_external_subject ON users (external_subject);
CREATE INDEX ix_users_thaid_reference_hash ON users (thaid_reference_hash);
CREATE TABLE document_checks (
	id INTEGER NOT NULL,
	user_id INTEGER NOT NULL,
	template_id INTEGER NOT NULL,
	original_filename VARCHAR(255) NOT NULL,
	stored_filename VARCHAR(255) NOT NULL,
	selected_standard_ids_json TEXT NOT NULL,
	data_classification VARCHAR(30) NOT NULL,
	processing_provider VARCHAR(50) NOT NULL,
	domain_slug VARCHAR(50) DEFAULT 'general' NOT NULL,
	domain_subdomain VARCHAR(150),
	assessment_use_case VARCHAR(255),
	domain_review_json TEXT,
	extracted_text TEXT,
	extracted_headings_json TEXT,
	matched_sections_json TEXT,
	missing_sections_json TEXT,
	section_scores_json TEXT,
	completeness_score FLOAT,
	completeness_passed BOOLEAN,
	thai_recommendations TEXT,
	compliance_results_json TEXT,
	compliance_score FLOAT,
	maturity_level VARCHAR(50),
	standard_summary_json TEXT,
	kg_summary_json TEXT,
	gemini_summary_json TEXT,
	local_model_summary_json TEXT,
	report_pdf_path VARCHAR(500),
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id),
	FOREIGN KEY(template_id) REFERENCES templates (id)
);
CREATE INDEX ix_document_checks_domain_slug ON document_checks (domain_slug);
CREATE TABLE standard_items (
	id INTEGER NOT NULL,
	standard_id INTEGER NOT NULL,
	item_code VARCHAR(100) NOT NULL,
	category VARCHAR(255),
	title TEXT NOT NULL,
	keywords_json TEXT NOT NULL,
	weight FLOAT NOT NULL,
	order_index INTEGER NOT NULL,
	is_enabled BOOLEAN NOT NULL,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	FOREIGN KEY(standard_id) REFERENCES standards (id)
);
CREATE TABLE committee_assignments (
	id INTEGER NOT NULL,
	check_id INTEGER NOT NULL,
	committee_user_id INTEGER NOT NULL,
	is_active BOOLEAN NOT NULL,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	FOREIGN KEY(check_id) REFERENCES document_checks (id),
	FOREIGN KEY(committee_user_id) REFERENCES users (id)
);
CREATE TABLE document_files (
	id INTEGER NOT NULL,
	check_id INTEGER NOT NULL,
	original_filename VARCHAR(255) NOT NULL,
	stored_filename VARCHAR(255) NOT NULL,
	page_count INTEGER NOT NULL,
	extracted_text TEXT,
	pages_json TEXT,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	FOREIGN KEY(check_id) REFERENCES document_checks (id) ON DELETE CASCADE
);
CREATE INDEX ix_document_files_check_id ON document_files (check_id);
CREATE TABLE domain_assessments (
	id INTEGER NOT NULL,
	user_id INTEGER NOT NULL,
	domain_slug VARCHAR(50) NOT NULL,
	name VARCHAR(255) NOT NULL,
	organization_name VARCHAR(255),
	organization_context TEXT,
	profile_json TEXT,
	status VARCHAR(30) NOT NULL,
	current_step INTEGER NOT NULL,
	data_classification VARCHAR(30),
	check_id INTEGER,
	config_snapshot_json TEXT,
	snapshot_hash VARCHAR(64),
	pack_version VARCHAR(40),
	frozen_at DATETIME,
	summary_json TEXT,
	scoring_version VARCHAR(40),
	last_run_at DATETIME,
	run_note TEXT,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id),
	FOREIGN KEY(check_id) REFERENCES document_checks (id)
);
CREATE INDEX ix_domain_assessments_check_id ON domain_assessments (check_id);
CREATE INDEX ix_domain_assessments_domain_slug ON domain_assessments (domain_slug);
CREATE INDEX ix_domain_assessments_status ON domain_assessments (status);
CREATE INDEX ix_domain_assessments_user_id ON domain_assessments (user_id);
CREATE TABLE assessment_applicability_decisions (
	id INTEGER NOT NULL,
	assessment_id INTEGER NOT NULL,
	target_type VARCHAR(20) NOT NULL,
	target_id VARCHAR(60) NOT NULL,
	override_status VARCHAR(30),
	confirmed BOOLEAN NOT NULL,
	reason TEXT,
	decided_by INTEGER,
	decided_by_email VARCHAR(255),
	decided_at DATETIME,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	CONSTRAINT uq_applicability_target UNIQUE (assessment_id, target_type, target_id),
	FOREIGN KEY(assessment_id) REFERENCES domain_assessments (id) ON DELETE CASCADE,
	FOREIGN KEY(decided_by) REFERENCES users (id)
);
CREATE INDEX ix_assessment_applicability_decisions_assessment_id ON assessment_applicability_decisions (assessment_id);
CREATE TABLE committee_reviews (
	id INTEGER NOT NULL,
	assignment_id INTEGER NOT NULL,
	committee_user_id INTEGER NOT NULL,
	check_id INTEGER NOT NULL,
	scores_json TEXT,
	comments TEXT,
	report_pdf_path VARCHAR(500),
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	FOREIGN KEY(assignment_id) REFERENCES committee_assignments (id),
	FOREIGN KEY(committee_user_id) REFERENCES users (id),
	FOREIGN KEY(check_id) REFERENCES document_checks (id)
);
CREATE TABLE domain_assessment_findings (
	id INTEGER NOT NULL,
	assessment_id INTEGER NOT NULL,
	control_id VARCHAR(40) NOT NULL,
	state VARCHAR(30) NOT NULL,
	level INTEGER,
	proposed_level INTEGER,
	critical BOOLEAN NOT NULL,
	coverage_ratio FLOAT,
	confidence VARCHAR(10),
	compliance_status VARCHAR(30),
	reason TEXT,
	gap TEXT,
	recommendation TEXT,
	method VARCHAR(40),
	human_level INTEGER,
	human_note TEXT,
	human_stance VARCHAR(20),
	reviewed_by INTEGER,
	reviewed_by_email VARCHAR(255),
	reviewed_at DATETIME,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	CONSTRAINT uq_finding_control UNIQUE (assessment_id, control_id),
	FOREIGN KEY(assessment_id) REFERENCES domain_assessments (id) ON DELETE CASCADE,
	FOREIGN KEY(reviewed_by) REFERENCES users (id)
);
CREATE INDEX ix_domain_assessment_findings_assessment_id ON domain_assessment_findings (assessment_id);
CREATE INDEX ix_domain_assessment_findings_control_id ON domain_assessment_findings (control_id);
CREATE INDEX ix_domain_assessment_findings_critical ON domain_assessment_findings (critical);
CREATE INDEX ix_domain_assessment_findings_state ON domain_assessment_findings (state);
CREATE TABLE evidence_control_mappings (
	id INTEGER NOT NULL,
	assessment_id INTEGER NOT NULL,
	requirement_id VARCHAR(60) NOT NULL,
	document_file_id INTEGER NOT NULL,
	page INTEGER,
	snippet TEXT,
	matched_keywords_json TEXT,
	relevance FLOAT,
	source VARCHAR(20) NOT NULL,
	created_by INTEGER,
	created_at DATETIME,
	updated_at DATETIME,
	PRIMARY KEY (id),
	FOREIGN KEY(assessment_id) REFERENCES domain_assessments (id) ON DELETE CASCADE,
	FOREIGN KEY(document_file_id) REFERENCES document_files (id)
);
CREATE INDEX ix_evidence_control_mappings_assessment_id ON evidence_control_mappings (assessment_id);
CREATE INDEX ix_evidence_control_mappings_document_file_id ON evidence_control_mappings (document_file_id);
CREATE INDEX ix_evidence_control_mappings_requirement_id ON evidence_control_mappings (requirement_id);
