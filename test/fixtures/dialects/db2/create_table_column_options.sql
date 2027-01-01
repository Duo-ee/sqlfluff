-- Db2 CREATE TABLE column options.
-- https://www.ibm.com/docs/en/db2/11.5?topic=statements-create-table

CREATE TABLE t_with_default (c INT WITH DEFAULT);

CREATE TABLE t_with_default_value (c INT NOT NULL WITH DEFAULT 0);

CREATE TABLE t_default_timestamp (
    date_added TIMESTAMP WITH DEFAULT CURRENT TIMESTAMP
);

CREATE TABLE t_hidden (c INT IMPLICITLY HIDDEN);

CREATE TABLE t_not_hidden (c INT NOT HIDDEN);

CREATE TABLE t_lob (c CLOB(1M) LOGGED COMPACT INLINE LENGTH 100);

CREATE TABLE t_lob_not_logged (c BLOB(1M) NOT LOGGED NOT COMPACT);

CREATE TABLE t_check_attrs (
    c INT CONSTRAINT c1 CHECK (c > 0) NOT ENFORCED ENABLE QUERY OPTIMIZATION
);

CREATE TABLE t_pk_not_enforced (c INT PRIMARY KEY NOT ENFORCED);

CREATE TABLE t_period (
    s DATE NOT NULL,
    e DATE NOT NULL,
    PERIOD BUSINESS_TIME (s, e)
);

CREATE TABLE t_system_period (
    s TIMESTAMP NOT NULL,
    e TIMESTAMP NOT NULL,
    PERIOD SYSTEM_TIME (s, e)
);
