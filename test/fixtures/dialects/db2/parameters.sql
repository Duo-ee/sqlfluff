-- Db2 parameter markers and host variables.
-- https://www.ibm.com/docs/en/db2/11.5?topic=variables-host

SELECT * FROM t WHERE c = ?;

SELECT * FROM t WHERE c = :hv;

SELECT * FROM t WHERE c = :hv:ind;

INSERT INTO t VALUES (?, :hv);
