:setvar DatabaseName "HippraCommercialAnalytics"
USE [$(DatabaseName)];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
GO

CREATE TABLE ref.us_state (
    state_code char(2) NOT NULL PRIMARY KEY,
    state_name nvarchar(80) NOT NULL,
    region varchar(20) NOT NULL
);
INSERT ref.us_state(state_code,state_name,region) VALUES
('AL','Alabama','South'),('AK','Alaska','West'),('AZ','Arizona','West'),('AR','Arkansas','South'),
('CA','California','West'),('CO','Colorado','West'),('CT','Connecticut','Northeast'),('DE','Delaware','South'),
('DC','District of Columbia','South'),('FL','Florida','South'),('GA','Georgia','South'),('HI','Hawaii','West'),
('ID','Idaho','West'),('IL','Illinois','Midwest'),('IN','Indiana','Midwest'),('IA','Iowa','Midwest'),
('KS','Kansas','Midwest'),('KY','Kentucky','South'),('LA','Louisiana','South'),('ME','Maine','Northeast'),
('MD','Maryland','South'),('MA','Massachusetts','Northeast'),('MI','Michigan','Midwest'),('MN','Minnesota','Midwest'),
('MS','Mississippi','South'),('MO','Missouri','Midwest'),('MT','Montana','West'),('NE','Nebraska','Midwest'),
('NV','Nevada','West'),('NH','New Hampshire','Northeast'),('NJ','New Jersey','Northeast'),('NM','New Mexico','West'),
('NY','New York','Northeast'),('NC','North Carolina','South'),('ND','North Dakota','Midwest'),('OH','Ohio','Midwest'),
('OK','Oklahoma','South'),('OR','Oregon','West'),('PA','Pennsylvania','Northeast'),('RI','Rhode Island','Northeast'),
('SC','South Carolina','South'),('SD','South Dakota','Midwest'),('TN','Tennessee','South'),('TX','Texas','South'),
('UT','Utah','West'),('VT','Vermont','Northeast'),('VA','Virginia','South'),('WA','Washington','West'),
('WV','West Virginia','South'),('WI','Wisconsin','Midwest'),('WY','Wyoming','West');
GO

SELECT
    CAST(rndrng_npi AS varchar(20)) AS npi,
    NULLIF(LTRIM(RTRIM(rndrng_prvdr_ent_cd)), '') AS entity_code,
    NULLIF(LTRIM(RTRIM(rndrng_prvdr_type)), '') AS raw_specialty,
    NULLIF(LTRIM(RTRIM(rndrng_prvdr_state_abrvtn)), '') AS state_code,
    NULLIF(LTRIM(RTRIM(rndrng_prvdr_zip5)), '') AS zip_value,
    NULLIF(LTRIM(RTRIM(rndrng_prvdr_cntry)), '') AS country_code,
    NULLIF(LTRIM(RTRIM(rndrng_prvdr_ruca)), '') AS ruca_code,
    NULLIF(LTRIM(RTRIM(rndrng_prvdr_ruca_desc)), '') AS ruca_description,
    TRY_CONVERT(decimal(18,2), NULLIF(REPLACE(tot_benes, ',', ''), '')) AS total_beneficiaries,
    TRY_CONVERT(decimal(18,2), NULLIF(REPLACE(tot_srvcs, ',', ''), '')) AS total_services,
    CASE WHEN LEN(LTRIM(RTRIM(rndrng_npi))) = 10 AND TRY_CONVERT(bigint,LTRIM(RTRIM(rndrng_npi))) IS NOT NULL THEN 1 ELSE 0 END AS is_valid_npi,
    CASE
      WHEN UPPER(COALESCE(NULLIF(LTRIM(RTRIM(rndrng_prvdr_cntry)),''),'US')) NOT IN ('US','USA') THEN 'FOREIGN'
      WHEN UPPER(NULLIF(LTRIM(RTRIM(rndrng_prvdr_state_abrvtn)),'')) IN ('AA','AE','AP') THEN 'MILITARY'
      WHEN s.state_code IS NOT NULL THEN 'DOMESTIC'
      WHEN UPPER(NULLIF(LTRIM(RTRIM(rndrng_prvdr_state_abrvtn)),'')) IN ('AS','GU','MP','PR','VI') THEN 'DOMESTIC_TERRITORY'
      ELSE 'UNRESOLVED'
    END AS location_class,
    CASE
      WHEN NULLIF(LTRIM(RTRIM(rndrng_prvdr_zip5)),'') IS NULL THEN 'MISSING'
      WHEN UPPER(NULLIF(LTRIM(RTRIM(rndrng_prvdr_state_abrvtn)),'')) IN ('AA','AE','AP') THEN 'MILITARY'
      WHEN UPPER(COALESCE(NULLIF(LTRIM(RTRIM(rndrng_prvdr_cntry)),''),'US')) NOT IN ('US','USA') THEN 'FOREIGN'
      WHEN s.state_code IS NOT NULL AND LEN(LTRIM(RTRIM(rndrng_prvdr_zip5)))=5 AND TRY_CONVERT(int,LTRIM(RTRIM(rndrng_prvdr_zip5))) IS NOT NULL THEN 'DOMESTIC_STANDARD'
      WHEN s.state_code IS NOT NULL OR UPPER(NULLIF(LTRIM(RTRIM(rndrng_prvdr_state_abrvtn)),'')) IN ('AS','GU','MP','PR','VI') THEN 'DOMESTIC_NONSTANDARD'
      ELSE 'UNRESOLVED'
    END AS zip_class,
    CASE
      WHEN rndrng_prvdr_type = 'Nurse Practitioner' THEN 'NURSE_PRACTITIONER'
      WHEN rndrng_prvdr_type = 'Physician Assistant' THEN 'PHYSICIAN_ASSISTANT'
      WHEN rndrng_prvdr_type IN (
        'Anesthesiology Assistant','Audiologist','Certified Clinical Nurse Specialist','Certified Nurse Midwife',
        'Certified Registered Nurse Anesthetist (CRNA)','Chiropractic','Dental Anesthesiology','Dentist',
        'Licensed Clinical Social Worker','Licensed Professional Counselor','Marriage and Family Therapist',
        'Maxillofacial Surgery','Occupational Therapist in Private Practice','Optometry','Oral Medicine',
        'Oral Surgery (Dentist only)','Oral and Maxillofacial Pathology','Oral and Maxillofacial Radiology',
        'Orofacial Pain','Periodontics','Pharmacy','Physical Therapist in Private Practice','Podiatry',
        'Prosthodontics','Psychologist, Clinical','Registered Dietitian or Nutrition Professional','Speech Language Pathologist'
      ) THEN 'OTHER_CLINICAL_PROFESSION'
      WHEN rndrng_prvdr_ent_cd = 'I' AND rndrng_prvdr_type NOT LIKE '%Supplier%' AND rndrng_prvdr_type NOT IN (
        'Ambulance Service Provider','Clinic or Group Practice','Clinical Laboratory','Independent Diagnostic Testing Facility (IDTF)',
        'Mass Immunizer Roster Biller','Portable X-Ray Supplier','Slide Preparation Facility','Unknown Supplier/Provider Specialty'
      ) THEN 'PHYSICIAN_MD_DO'
      ELSE 'NONCLINICAL_OR_ORGANIZATION'
    END AS profession_group,
    CASE
      WHEN rndrng_prvdr_type IN ('Family Practice','General Practice','Internal Medicine','Geriatric Medicine','Preventive Medicine','Osteopathic Manipulative Medicine') THEN 'PRIMARY_CARE'
      WHEN rndrng_prvdr_type LIKE '%Cardio%' OR rndrng_prvdr_type IN ('Cardiac Surgery','Advanced Heart Failure and Transplant Cardiology','Peripheral Vascular Disease','Vascular Surgery') THEN 'CARDIOVASCULAR'
      WHEN rndrng_prvdr_type LIKE '%Oncology%' OR rndrng_prvdr_type LIKE 'Hematolog%' OR rndrng_prvdr_type LIKE '%Transplantation%' THEN 'ONCOLOGY_HEMATOLOGY'
      WHEN rndrng_prvdr_type LIKE '%Surgery%' OR rndrng_prvdr_type IN ('Colorectal Surgery (Proctology)','Neurosurgery','Otolaryngology','Urology') THEN 'SURGICAL'
      WHEN rndrng_prvdr_type IN ('Neurology','Neuropsychiatry','Epileptologists','Psychiatry','Geriatric Psychiatry','Sleep Medicine') THEN 'NEURO_BEHAVIORAL'
      WHEN rndrng_prvdr_type IN ('Emergency Medicine','Hospitalist','Critical Care (Intensivists)','Hospice and Palliative Care') THEN 'ACUTE_CARE'
      WHEN rndrng_prvdr_type IN ('Nurse Practitioner','Physician Assistant') THEN 'ADVANCED_PRACTICE'
      WHEN rndrng_prvdr_type IN ('Diagnostic Radiology','Interventional Radiology','Radiation Oncology','Nuclear Medicine','Pathology') THEN 'DIAGNOSTIC_THERAPEUTIC'
      WHEN rndrng_prvdr_type IN ('Allergy/ Immunology','Dermatology','Endocrinology','Gastroenterology','Infectious Disease','Nephrology','Pulmonary Disease','Rheumatology') THEN 'MEDICAL_SPECIALTY'
      WHEN rndrng_prvdr_type IN ('Obstetrics & Gynecology','Gynecological Oncology') THEN 'WOMENS_HEALTH'
      WHEN rndrng_prvdr_type IN ('Anesthesiology','Pain Management','Interventional Pain Management','Physical Medicine and Rehabilitation','Sports Medicine') THEN 'ANESTHESIA_PAIN_REHAB'
      WHEN rndrng_prvdr_type IN ('Nurse Practitioner','Physician Assistant') THEN 'ADVANCED_PRACTICE'
      ELSE 'OTHER'
    END AS commercial_specialty_group
INTO stg.provider
FROM raw.cms_provider p
LEFT JOIN ref.us_state s ON s.state_code = UPPER(NULLIF(LTRIM(RTRIM(p.rndrng_prvdr_state_abrvtn)),''));
GO
CREATE INDEX ix_provider_npi ON stg.provider(npi);
CREATE INDEX ix_provider_market ON stg.provider(profession_group,location_class,state_code,commercial_specialty_group);
GO

SELECT
    CAST(facility_id AS varchar(20)) AS facility_id,
    NULLIF(LTRIM(RTRIM(facility_name)),'') AS facility_name,
    NULLIF(LTRIM(RTRIM(state)),'') AS state_code,
    NULLIF(LTRIM(RTRIM(zip_code)),'') AS zip_code,
    NULLIF(LTRIM(RTRIM(countyparish)),'') AS county_name,
    NULLIF(LTRIM(RTRIM(hospital_type)),'') AS hospital_type,
    NULLIF(LTRIM(RTRIM(hospital_ownership)),'') AS hospital_ownership,
    NULLIF(LTRIM(RTRIM(emergency_services)),'') AS emergency_services,
    TRY_CONVERT(int,NULLIF(LTRIM(RTRIM(hospital_overall_rating)),'')) AS hospital_rating,
    CASE
      WHEN NULLIF(LTRIM(RTRIM(hospital_overall_rating)),'') IS NULL THEN 'MISSING_NO_VALUE'
      WHEN TRY_CONVERT(int,NULLIF(LTRIM(RTRIM(hospital_overall_rating)),'')) IS NOT NULL THEN 'APPLICABLE_REPORTED'
      WHEN LOWER(hospital_overall_rating) LIKE '%not available%' THEN 'NOT_AVAILABLE'
      WHEN LOWER(hospital_overall_rating) LIKE '%not applicable%' THEN 'NOT_APPLICABLE'
      ELSE 'UNRESOLVED_TEXT'
    END AS rating_applicability,
    CASE WHEN NULLIF(LTRIM(RTRIM(facility_id)),'') IS NOT NULL THEN 1 ELSE 0 END AS has_facility_id,
    CASE WHEN s.state_code IS NOT NULL THEN 'DOMESTIC' ELSE 'UNRESOLVED' END AS location_class
INTO stg.hospital
FROM raw.cms_hospital h
LEFT JOIN ref.us_state s ON s.state_code = UPPER(NULLIF(LTRIM(RTRIM(h.state)),''));
GO
CREATE INDEX ix_hospital_facility ON stg.hospital(facility_id);
CREATE INDEX ix_hospital_market ON stg.hospital(hospital_type,state_code,hospital_ownership);
GO

SELECT raw_specialty, profession_group, commercial_specialty_group, COUNT_BIG(*) AS source_rows, COUNT_BIG(DISTINCT npi) AS distinct_providers
INTO ref.specialty_mapping
FROM stg.provider
GROUP BY raw_specialty, profession_group, commercial_specialty_group;
GO
SELECT hospital_type, hospital_ownership, COUNT_BIG(*) AS source_rows, COUNT_BIG(DISTINCT facility_id) AS distinct_hospitals
INTO ref.hospital_mapping
FROM stg.hospital
GROUP BY hospital_type, hospital_ownership;
GO

CREATE TABLE mart.market_metric (
    market_unit varchar(20) NOT NULL,
    metric_name varchar(80) NOT NULL,
    metric_value bigint NOT NULL,
    definition nvarchar(1000) NOT NULL,
    CONSTRAINT pk_market_metric PRIMARY KEY(market_unit,metric_name)
);
INSERT mart.market_metric VALUES
('PROVIDER','SOURCE_ROWS',(SELECT COUNT_BIG(*) FROM raw.cms_provider),'Rows in the pinned CMS provider snapshot.'),
('PROVIDER','DISTINCT_NPI',(SELECT COUNT_BIG(DISTINCT npi) FROM stg.provider),'Distinct NPI text identifiers in the source.'),
('PROVIDER','VALID_NPI',(SELECT COUNT_BIG(DISTINCT npi) FROM stg.provider WHERE is_valid_npi=1),'Distinct syntactically valid 10 digit NPI identifiers.'),
('PROVIDER','INVALID_NPI',(SELECT COUNT_BIG(DISTINCT npi) FROM stg.provider WHERE is_valid_npi=0),'Distinct missing or syntactically invalid NPI identifiers.'),
('PROVIDER','BROAD_TAM',(SELECT COUNT_BIG(DISTINCT npi) FROM stg.provider WHERE is_valid_npi=1),'Distinct valid provider identifiers in the CMS snapshot. This is not all US clinicians.'),
('PROVIDER','RULE_BASED_SAM',(SELECT COUNT_BIG(DISTINCT npi) FROM stg.provider WHERE is_valid_npi=1 AND location_class='DOMESTIC' AND profession_group IN ('PHYSICIAN_MD_DO','NURSE_PRACTITIONER','PHYSICIAN_ASSISTANT')),'US national MD/DO, NP and PA records under the approved target definition; no specialty or activity minimum.'),
('HOSPITAL','SOURCE_ROWS',(SELECT COUNT_BIG(*) FROM raw.cms_hospital),'Rows in the pinned CMS hospital snapshot.'),
('HOSPITAL','DISTINCT_FACILITY_ID',(SELECT COUNT_BIG(DISTINCT facility_id) FROM stg.hospital WHERE facility_id IS NOT NULL),'Distinct Facility ID text identifiers.'),
('HOSPITAL','DUPLICATE_FACILITY_ROWS',(SELECT COALESCE(SUM(c-1),0) FROM (SELECT facility_id,COUNT_BIG(*) c FROM stg.hospital WHERE facility_id IS NOT NULL GROUP BY facility_id HAVING COUNT_BIG(*)>1)d),'Rows above one per Facility ID.'),
('HOSPITAL','MISSING_FACILITY_ID',(SELECT COUNT_BIG(*) FROM stg.hospital WHERE facility_id IS NULL),'Rows missing Facility ID.'),
('HOSPITAL','BROAD_TAM',(SELECT COUNT_BIG(DISTINCT facility_id) FROM stg.hospital WHERE facility_id IS NOT NULL),'Distinct Facility IDs in the CMS snapshot.'),
('HOSPITAL','RULE_BASED_SAM',(SELECT COUNT_BIG(DISTINCT facility_id) FROM stg.hospital WHERE facility_id IS NOT NULL AND location_class='DOMESTIC'),'All US certified hospital types and ownership categories under the approved target definition.');
GO

SELECT raw_specialty, COUNT_BIG(DISTINCT npi) provider_count INTO mart.provider_by_raw_specialty FROM stg.provider WHERE is_valid_npi=1 GROUP BY raw_specialty;
SELECT commercial_specialty_group, COUNT_BIG(DISTINCT npi) provider_count INTO mart.provider_by_specialty_group FROM stg.provider WHERE is_valid_npi=1 GROUP BY commercial_specialty_group;
SELECT COALESCE(state_code,'UNRESOLVED') state_code, COUNT_BIG(DISTINCT npi) provider_count INTO mart.provider_by_state FROM stg.provider WHERE is_valid_npi=1 GROUP BY COALESCE(state_code,'UNRESOLVED');
SELECT COALESCE(state_code,'UNRESOLVED') state_code, commercial_specialty_group, COUNT_BIG(DISTINCT npi) provider_count INTO mart.provider_by_specialty_state FROM stg.provider WHERE is_valid_npi=1 GROUP BY COALESCE(state_code,'UNRESOLVED'),commercial_specialty_group;
SELECT location_class, COUNT_BIG(DISTINCT npi) provider_count INTO mart.provider_by_location FROM stg.provider WHERE is_valid_npi=1 GROUP BY location_class;
SELECT zip_class, COUNT_BIG(*) source_rows, COUNT_BIG(DISTINCT npi) provider_count INTO mart.provider_zip_profile FROM stg.provider GROUP BY zip_class;
GO
SELECT hospital_type, COUNT_BIG(DISTINCT facility_id) hospital_count INTO mart.hospital_by_type FROM stg.hospital WHERE facility_id IS NOT NULL GROUP BY hospital_type;
SELECT COALESCE(state_code,'UNRESOLVED') state_code, COUNT_BIG(DISTINCT facility_id) hospital_count INTO mart.hospital_by_state FROM stg.hospital WHERE facility_id IS NOT NULL GROUP BY COALESCE(state_code,'UNRESOLVED');
SELECT COALESCE(state_code,'UNRESOLVED') state_code, hospital_type, COUNT_BIG(DISTINCT facility_id) hospital_count INTO mart.hospital_by_type_state FROM stg.hospital WHERE facility_id IS NOT NULL GROUP BY COALESCE(state_code,'UNRESOLVED'),hospital_type;
SELECT hospital_ownership, COUNT_BIG(DISTINCT facility_id) hospital_count INTO mart.hospital_by_ownership FROM stg.hospital WHERE facility_id IS NOT NULL GROUP BY hospital_ownership;
SELECT location_class, COUNT_BIG(DISTINCT facility_id) hospital_count INTO mart.hospital_by_location FROM stg.hospital WHERE facility_id IS NOT NULL GROUP BY location_class;
SELECT hospital_type,rating_applicability,COUNT_BIG(*) hospital_count INTO mart.hospital_rating_missingness FROM stg.hospital GROUP BY hospital_type,rating_applicability;
GO

CREATE TABLE qa.test_result (
    test_name varchar(160) NOT NULL PRIMARY KEY,
    severity varchar(20) NOT NULL,
    passed bit NOT NULL,
    observed_value nvarchar(1000) NULL,
    expected_value nvarchar(1000) NULL,
    tested_at_utc datetime2(0) NOT NULL DEFAULT SYSUTCDATETIME()
);
INSERT qa.test_result(test_name,severity,passed,observed_value,expected_value) VALUES
('provider_source_rows','CRITICAL',CASE WHEN (SELECT COUNT_BIG(*) FROM raw.cms_provider)=1296739 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT_BIG(*) FROM raw.cms_provider)),'1296739'),
('provider_raw_columns','CRITICAL',CASE WHEN (SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID('raw.cms_provider'))=81 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID('raw.cms_provider'))),'81'),
('hospital_source_rows','CRITICAL',CASE WHEN (SELECT COUNT_BIG(*) FROM raw.cms_hospital)=5432 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT_BIG(*) FROM raw.cms_hospital)),'5432'),
('hospital_raw_columns','CRITICAL',CASE WHEN (SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID('raw.cms_hospital'))=38 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID('raw.cms_hospital'))),'38'),
('provider_identifier_is_text','CRITICAL',CASE WHEN (SELECT t.name FROM sys.columns c JOIN sys.types t ON t.user_type_id=c.user_type_id WHERE c.object_id=OBJECT_ID('raw.cms_provider') AND c.name='rndrng_npi') IN ('nvarchar','varchar') THEN 1 ELSE 0 END,(SELECT t.name FROM sys.columns c JOIN sys.types t ON t.user_type_id=c.user_type_id WHERE c.object_id=OBJECT_ID('raw.cms_provider') AND c.name='rndrng_npi'),'nvarchar or varchar'),
('hospital_identifier_is_text','CRITICAL',CASE WHEN (SELECT t.name FROM sys.columns c JOIN sys.types t ON t.user_type_id=c.user_type_id WHERE c.object_id=OBJECT_ID('raw.cms_hospital') AND c.name='facility_id') IN ('nvarchar','varchar') THEN 1 ELSE 0 END,(SELECT t.name FROM sys.columns c JOIN sys.types t ON t.user_type_id=c.user_type_id WHERE c.object_id=OBJECT_ID('raw.cms_hospital') AND c.name='facility_id'),'nvarchar or varchar'),
('hospital_facility_id_unique','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM stg.hospital WHERE facility_id IS NOT NULL GROUP BY facility_id HAVING COUNT_BIG(*)>1) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COALESCE(SUM(c-1),0) FROM (SELECT COUNT_BIG(*) c FROM stg.hospital WHERE facility_id IS NOT NULL GROUP BY facility_id HAVING COUNT_BIG(*)>1)d)),'0 duplicate rows'),
('no_provider_market_join_explosion','CRITICAL',CASE WHEN (SELECT COUNT_BIG(*) FROM stg.provider)=(SELECT COUNT_BIG(*) FROM raw.cms_provider) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT_BIG(*) FROM stg.provider)),CONVERT(varchar(30),(SELECT COUNT_BIG(*) FROM raw.cms_provider))),
('no_hospital_market_join_explosion','CRITICAL',CASE WHEN (SELECT COUNT_BIG(*) FROM stg.hospital)=(SELECT COUNT_BIG(*) FROM raw.cms_hospital) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT_BIG(*) FROM stg.hospital)),CONVERT(varchar(30),(SELECT COUNT_BIG(*) FROM raw.cms_hospital))),
('hospital_missing_rating_not_zero','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM stg.hospital WHERE rating_applicability<>'APPLICABLE_REPORTED' AND hospital_rating=0) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT_BIG(*) FROM stg.hospital WHERE rating_applicability<>'APPLICABLE_REPORTED' AND hospital_rating=0)),'0');
GO
