-- Source-of-truth table for general health-condition rules (Azure SQL Database).
-- ingestion/ingest_conditions.py can read from this table (--source sql) or from
-- sample_data/health_conditions.csv (--source csv) and push rows into Azure AI Search.

CREATE TABLE dbo.health_condition_rules (
    rule_id         VARCHAR(20)    NOT NULL PRIMARY KEY,
    condition_name  NVARCHAR(200)  NOT NULL,
    synonyms        NVARCHAR(1000) NULL,      -- semicolon-separated
    icd10_prefix    VARCHAR(10)    NULL,
    marker          VARCHAR(50)    NULL,      -- canonical marker name, NULL when rule applies on diagnosis alone
    operator        VARCHAR(10)    NOT NULL CHECK (operator IN ('<','<=','>','>=','==','between','present')),
    threshold       DECIMAL(10,2)  NULL,
    threshold_max   DECIMAL(10,2)  NULL,
    unit            VARCHAR(30)    NULL,
    outcome         VARCHAR(20)    NOT NULL CHECK (outcome IN ('NOT_COVERED','REFER','COVERED')),
    rule_text       NVARCHAR(1000) NOT NULL,
    effective_from  DATE           NOT NULL
);

INSERT INTO dbo.health_condition_rules VALUES
('HCR-001','Type 2 Diabetes Mellitus','type 2 diabetes;T2DM;diabetes mellitus type 2;non-insulin dependent diabetes','E11','HbA1c','<',44,NULL,'mmol/mol','NOT_COVERED','Diabetes where HbA1c is less than 44 mmol/mol is not covered.','2026-01-01'),
('HCR-002','Type 2 Diabetes Mellitus','type 2 diabetes;T2DM;diabetes mellitus type 2','E11','HbA1c','>=',75,NULL,'mmol/mol','REFER','Diabetes with HbA1c of 75 mmol/mol or above indicates poor control and must be referred to medical underwriting.','2026-01-01'),
('HCR-003','Essential Hypertension','hypertension;high blood pressure;HTN','I10','systolic_bp','>=',160,NULL,'mmHg','REFER','Hypertension with systolic blood pressure of 160 mmHg or above must be referred to medical underwriting.','2026-01-01'),
('HCR-004','Essential Hypertension','hypertension;high blood pressure;HTN','I10','diastolic_bp','>=',100,NULL,'mmHg','REFER','Hypertension with diastolic blood pressure of 100 mmHg or above must be referred to medical underwriting.','2026-01-01'),
('HCR-005','Obesity','obese;morbid obesity;severe obesity','E66','BMI','>=',40,NULL,'kg/m2','NOT_COVERED','Treatment where BMI is 40 kg/m2 or above and obesity is the primary reason for treatment is not covered.','2026-01-01'),
('HCR-006','Asthma','bronchial asthma;intermittent asthma','J45',NULL,'present',NULL,NULL,NULL,'COVERED','Acute exacerbations of asthma are covered until stabilised; routine asthma management follows the product handbook.','2026-01-01'),
('HCR-007','Chronic Kidney Disease','CKD;chronic renal failure','N18','eGFR','<',30,NULL,'mL/min/1.73m2','NOT_COVERED','Chronic kidney disease with eGFR below 30 (stage 4 or 5) is not covered.','2026-01-01'),
('HCR-008','Hypercholesterolaemia','high cholesterol;hyperlipidaemia','E78','total_cholesterol','>=',7.5,NULL,'mmol/L','REFER','Total cholesterol of 7.5 mmol/L or above must be referred to medical underwriting.','2026-01-01'),
('HCR-009','Meniscal Tear','torn meniscus;meniscus tear;medial meniscal tear;lateral meniscal tear','S83.2',NULL,'present',NULL,NULL,NULL,'COVERED','Acute meniscal tears caused by injury are covered as an acute musculoskeletal condition.','2026-01-01'),
('HCR-010','Pre-diabetes','impaired glucose tolerance;non-diabetic hyperglycaemia','R73','HbA1c','between',42,47,'mmol/mol','REFER','HbA1c between 42 and 47 mmol/mol (pre-diabetes range) must be referred to medical underwriting.','2026-01-01');
