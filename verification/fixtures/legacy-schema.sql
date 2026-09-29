
CREATE TABLE automation_rules (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	event VARCHAR(15) NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	position INTEGER NOT NULL, 
	conditions_json JSON NOT NULL, 
	actions_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
)

;


CREATE TABLE business_hours (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	timezone VARCHAR(64) NOT NULL, 
	schedule_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
)

;


CREATE TABLE canned_replies (
	id INTEGER NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	body_template TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (title)
)

;


CREATE TABLE macros (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	description TEXT, 
	actions_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
)

;


CREATE TABLE organizations (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
)

;


CREATE TABLE reports (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	definition_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
)

;


CREATE TABLE ticket_tags (
	id INTEGER NOT NULL, 
	name VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
)

;


CREATE TABLE webhooks (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	target_url VARCHAR(500) NOT NULL, 
	secret_hash VARCHAR(255) NOT NULL, 
	event_types_json JSON NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
)

;


CREATE TABLE customers (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	phone VARCHAR(64), 
	company VARCHAR(255), 
	organization_id INTEGER, 
	notes TEXT, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (email), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id)
)

;


CREATE TABLE slas (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	first_response_minutes INTEGER NOT NULL, 
	next_response_minutes INTEGER NOT NULL, 
	resolution_minutes INTEGER NOT NULL, 
	business_hours_id INTEGER, 
	pause_on_pending BOOLEAN NOT NULL, 
	pause_on_hold BOOLEAN NOT NULL, 
	is_default BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name), 
	FOREIGN KEY(business_hours_id) REFERENCES business_hours (id)
)

;


CREATE TABLE teams (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	description TEXT, 
	business_hours_id INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name), 
	FOREIGN KEY(business_hours_id) REFERENCES business_hours (id)
)

;


CREATE TABLE channels (
	id INTEGER NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	type VARCHAR(5) NOT NULL, 
	address VARCHAR(255), 
	signature TEXT, 
	routing_team_id INTEGER, 
	config_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name), 
	FOREIGN KEY(routing_team_id) REFERENCES teams (id)
)

;


CREATE TABLE users (
	id INTEGER NOT NULL, 
	full_name VARCHAR(255) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(15) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	customer_id INTEGER, 
	preferences_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (email), 
	FOREIGN KEY(customer_id) REFERENCES customers (id)
)

;


CREATE TABLE api_tokens (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	label VARCHAR(255) NOT NULL, 
	token_hash VARCHAR(255) NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_used_at DATETIME, 
	expires_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (token_hash)
)

;


CREATE TABLE audit_logs (
	id INTEGER NOT NULL, 
	actor_user_id INTEGER, 
	actor_customer_id INTEGER, 
	entity_type VARCHAR(64) NOT NULL, 
	entity_id VARCHAR(64) NOT NULL, 
	action VARCHAR(64) NOT NULL, 
	details_json JSON NOT NULL, 
	request_id VARCHAR(64), 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_user_id) REFERENCES users (id), 
	FOREIGN KEY(actor_customer_id) REFERENCES customers (id)
)

;


CREATE TABLE sessions (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(255) NOT NULL, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	last_seen_at DATETIME NOT NULL, 
	user_agent VARCHAR(500), 
	ip_address VARCHAR(128), 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (token_hash)
)

;


CREATE TABLE team_members (
	id INTEGER NOT NULL, 
	team_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_team_member UNIQUE (team_id, user_id), 
	FOREIGN KEY(team_id) REFERENCES teams (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

;


CREATE TABLE tickets (
	id INTEGER NOT NULL, 
	number INTEGER NOT NULL, 
	subject VARCHAR(255) NOT NULL, 
	type VARCHAR(64), 
	requester_id INTEGER NOT NULL, 
	status VARCHAR(8) NOT NULL, 
	priority VARCHAR(6) NOT NULL, 
	team_id INTEGER, 
	assignee_id INTEGER, 
	channel_id INTEGER, 
	sla_id INTEGER, 
	merged_into_id INTEGER, 
	custom_fields_json JSON NOT NULL, 
	metadata_json JSON NOT NULL, 
	archived BOOLEAN NOT NULL, 
	deleted BOOLEAN NOT NULL, 
	first_response_due_at DATETIME, 
	next_response_due_at DATETIME, 
	resolution_due_at DATETIME, 
	first_responded_at DATETIME, 
	resolved_at DATETIME, 
	closed_at DATETIME, 
	last_customer_message_at DATETIME, 
	last_agent_reply_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (number), 
	FOREIGN KEY(requester_id) REFERENCES customers (id), 
	FOREIGN KEY(team_id) REFERENCES teams (id), 
	FOREIGN KEY(assignee_id) REFERENCES users (id), 
	FOREIGN KEY(channel_id) REFERENCES channels (id), 
	FOREIGN KEY(sla_id) REFERENCES slas (id), 
	FOREIGN KEY(merged_into_id) REFERENCES tickets (id)
)

;


CREATE TABLE automation_runs (
	id INTEGER NOT NULL, 
	rule_id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	details_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(rule_id) REFERENCES automation_rules (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id)
)

;


CREATE TABLE inbound_messages (
	id INTEGER NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	external_id VARCHAR(255) NOT NULL, 
	ticket_id INTEGER, 
	channel_id INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_inbound_message UNIQUE (source, external_id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(channel_id) REFERENCES channels (id)
)

;


CREATE TABLE ticket_events (
	id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	actor_user_id INTEGER, 
	type VARCHAR(64) NOT NULL, 
	payload_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(actor_user_id) REFERENCES users (id)
)

;


CREATE TABLE ticket_followers (
	id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_ticket_follower UNIQUE (ticket_id, user_id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

;


CREATE TABLE ticket_messages (
	id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	author_user_id INTEGER, 
	author_customer_id INTEGER, 
	kind VARCHAR(8) NOT NULL, 
	body TEXT NOT NULL, 
	metadata_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(author_user_id) REFERENCES users (id), 
	FOREIGN KEY(author_customer_id) REFERENCES customers (id)
)

;


CREATE TABLE ticket_tag_links (
	id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	tag_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_ticket_tag_link UNIQUE (ticket_id, tag_id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(tag_id) REFERENCES ticket_tags (id)
)

;


CREATE TABLE attachments (
	id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	message_id INTEGER, 
	filename VARCHAR(255) NOT NULL, 
	content_type VARCHAR(255) NOT NULL, 
	size INTEGER NOT NULL, 
	storage_path VARCHAR(500) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(message_id) REFERENCES ticket_messages (id)
)

;