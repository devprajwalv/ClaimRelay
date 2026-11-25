\set ON_ERROR_STOP on
\getenv claims_pwd CLAIMS_DB_PASSWORD
\getenv refunds_pwd REFUNDS_DB_PASSWORD
\getenv budget_pwd BUDGET_DB_PASSWORD
\getenv notifications_pwd NOTIFICATIONS_DB_PASSWORD

CREATE ROLE claims LOGIN PASSWORD :'claims_pwd';
CREATE ROLE refunds LOGIN PASSWORD :'refunds_pwd';
CREATE ROLE budget LOGIN PASSWORD :'budget_pwd';
CREATE ROLE notifications LOGIN PASSWORD :'notifications_pwd';

CREATE DATABASE claims OWNER claims;
CREATE DATABASE refunds OWNER refunds;
CREATE DATABASE budget OWNER budget;
CREATE DATABASE notifications OWNER notifications;

REVOKE ALL ON DATABASE claims FROM PUBLIC;
REVOKE ALL ON DATABASE refunds FROM PUBLIC;
REVOKE ALL ON DATABASE budget FROM PUBLIC;
REVOKE ALL ON DATABASE notifications FROM PUBLIC;
