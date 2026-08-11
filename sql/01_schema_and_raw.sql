:setvar DatabaseName "HippraCommercialAnalytics"
:setvar ProviderPath "/var/opt/mssql/import/provider.csv"
:setvar HospitalPath "/var/opt/mssql/import/hospital.csv"

USE [master];
GO
IF DB_ID(N'$(DatabaseName)') IS NOT NULL
BEGIN
    ALTER DATABASE [$(DatabaseName)] SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE [$(DatabaseName)];
END;
GO
CREATE DATABASE [$(DatabaseName)];
GO
ALTER DATABASE [$(DatabaseName)] SET RECOVERY SIMPLE;
GO
USE [$(DatabaseName)];
GO

CREATE SCHEMA raw;
GO
CREATE SCHEMA stg;
GO
CREATE SCHEMA ref;
GO
CREATE SCHEMA mart;
GO
CREATE SCHEMA commercial;
GO
CREATE SCHEMA forecast;
GO
CREATE SCHEMA qa;
GO

CREATE TABLE raw.cms_provider (
    rndrng_npi nvarchar(1000) NULL,
    rndrng_prvdr_last_org_name nvarchar(1000) NULL,
    rndrng_prvdr_first_name nvarchar(1000) NULL,
    rndrng_prvdr_mi nvarchar(1000) NULL,
    rndrng_prvdr_crdntls nvarchar(1000) NULL,
    rndrng_prvdr_ent_cd nvarchar(1000) NULL,
    rndrng_prvdr_st1 nvarchar(1000) NULL,
    rndrng_prvdr_st2 nvarchar(1000) NULL,
    rndrng_prvdr_city nvarchar(1000) NULL,
    rndrng_prvdr_state_abrvtn nvarchar(1000) NULL,
    rndrng_prvdr_state_fips nvarchar(1000) NULL,
    rndrng_prvdr_zip5 nvarchar(1000) NULL,
    rndrng_prvdr_ruca nvarchar(1000) NULL,
    rndrng_prvdr_ruca_desc nvarchar(1000) NULL,
    rndrng_prvdr_cntry nvarchar(1000) NULL,
    rndrng_prvdr_type nvarchar(1000) NULL,
    rndrng_prvdr_mdcr_prtcptg_ind nvarchar(1000) NULL,
    tot_hcpcs_cds nvarchar(1000) NULL,
    tot_benes nvarchar(1000) NULL,
    tot_srvcs nvarchar(1000) NULL,
    tot_sbmtd_chrg nvarchar(1000) NULL,
    tot_mdcr_alowd_amt nvarchar(1000) NULL,
    tot_mdcr_pymt_amt nvarchar(1000) NULL,
    tot_mdcr_stdzd_amt nvarchar(1000) NULL,
    drug_sprsn_ind nvarchar(1000) NULL,
    drug_tot_hcpcs_cds nvarchar(1000) NULL,
    drug_tot_benes nvarchar(1000) NULL,
    drug_tot_srvcs nvarchar(1000) NULL,
    drug_sbmtd_chrg nvarchar(1000) NULL,
    drug_mdcr_alowd_amt nvarchar(1000) NULL,
    drug_mdcr_pymt_amt nvarchar(1000) NULL,
    drug_mdcr_stdzd_amt nvarchar(1000) NULL,
    med_sprsn_ind nvarchar(1000) NULL,
    med_tot_hcpcs_cds nvarchar(1000) NULL,
    med_tot_benes nvarchar(1000) NULL,
    med_tot_srvcs nvarchar(1000) NULL,
    med_sbmtd_chrg nvarchar(1000) NULL,
    med_mdcr_alowd_amt nvarchar(1000) NULL,
    med_mdcr_pymt_amt nvarchar(1000) NULL,
    med_mdcr_stdzd_amt nvarchar(1000) NULL,
    bene_avg_age nvarchar(1000) NULL,
    bene_age_lt_65_cnt nvarchar(1000) NULL,
    bene_age_65_74_cnt nvarchar(1000) NULL,
    bene_age_75_84_cnt nvarchar(1000) NULL,
    bene_age_gt_84_cnt nvarchar(1000) NULL,
    bene_feml_cnt nvarchar(1000) NULL,
    bene_male_cnt nvarchar(1000) NULL,
    bene_race_wht_cnt nvarchar(1000) NULL,
    bene_race_black_cnt nvarchar(1000) NULL,
    bene_race_api_cnt nvarchar(1000) NULL,
    bene_race_hspnc_cnt nvarchar(1000) NULL,
    bene_race_natind_cnt nvarchar(1000) NULL,
    bene_race_othr_cnt nvarchar(1000) NULL,
    bene_dual_cnt nvarchar(1000) NULL,
    bene_ndual_cnt nvarchar(1000) NULL,
    bene_cc_bh_adhd_othcd_v1_pct nvarchar(1000) NULL,
    bene_cc_bh_alcohol_drug_v1_pct nvarchar(1000) NULL,
    bene_cc_bh_tobacco_v1_pct nvarchar(1000) NULL,
    bene_cc_bh_alz_nonalzdem_v2_pct nvarchar(1000) NULL,
    bene_cc_bh_anxiety_v1_pct nvarchar(1000) NULL,
    bene_cc_bh_bipolar_v1_pct nvarchar(1000) NULL,
    bene_cc_bh_mood_v2_pct nvarchar(1000) NULL,
    bene_cc_bh_depress_v1_pct nvarchar(1000) NULL,
    bene_cc_bh_pd_v1_pct nvarchar(1000) NULL,
    bene_cc_bh_ptsd_v1_pct nvarchar(1000) NULL,
    bene_cc_bh_schizo_othpsy_v1_pct nvarchar(1000) NULL,
    bene_cc_ph_asthma_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_afib_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_cancer6_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_ckd_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_copd_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_diabetes_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_hf_nonihd_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_hyperlipidemia_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_hypertension_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_ischemicheart_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_osteoporosis_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_parkinson_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_arthritis_v2_pct nvarchar(1000) NULL,
    bene_cc_ph_stroke_tia_v2_pct nvarchar(1000) NULL,
    bene_avg_risk_scre nvarchar(1000) NULL
);
GO

CREATE TABLE raw.cms_hospital (
    facility_id nvarchar(1000) NULL,
    facility_name nvarchar(1000) NULL,
    address nvarchar(1000) NULL,
    citytown nvarchar(1000) NULL,
    state nvarchar(1000) NULL,
    zip_code nvarchar(1000) NULL,
    countyparish nvarchar(1000) NULL,
    telephone_number nvarchar(1000) NULL,
    hospital_type nvarchar(1000) NULL,
    hospital_ownership nvarchar(1000) NULL,
    emergency_services nvarchar(1000) NULL,
    meets_criteria_for_birthing_friendly_designation nvarchar(1000) NULL,
    hospital_overall_rating nvarchar(1000) NULL,
    hospital_overall_rating_footnote nvarchar(1000) NULL,
    mort_group_measure_count nvarchar(1000) NULL,
    count_of_facility_mort_measures nvarchar(1000) NULL,
    count_of_mort_measures_better nvarchar(1000) NULL,
    count_of_mort_measures_no_different nvarchar(1000) NULL,
    count_of_mort_measures_worse nvarchar(1000) NULL,
    mort_group_footnote nvarchar(1000) NULL,
    safety_group_measure_count nvarchar(1000) NULL,
    count_of_facility_safety_measures nvarchar(1000) NULL,
    count_of_safety_measures_better nvarchar(1000) NULL,
    count_of_safety_measures_no_different nvarchar(1000) NULL,
    count_of_safety_measures_worse nvarchar(1000) NULL,
    safety_group_footnote nvarchar(1000) NULL,
    readm_group_measure_count nvarchar(1000) NULL,
    count_of_facility_readm_measures nvarchar(1000) NULL,
    count_of_readm_measures_better nvarchar(1000) NULL,
    count_of_readm_measures_no_different nvarchar(1000) NULL,
    count_of_readm_measures_worse nvarchar(1000) NULL,
    readm_group_footnote nvarchar(1000) NULL,
    pt_exp_group_measure_count nvarchar(1000) NULL,
    count_of_facility_pt_exp_measures nvarchar(1000) NULL,
    pt_exp_group_footnote nvarchar(1000) NULL,
    te_group_measure_count nvarchar(1000) NULL,
    count_of_facility_te_measures nvarchar(1000) NULL,
    te_group_footnote nvarchar(1000) NULL
);
GO

CREATE TABLE qa.executed_script_registry (
    script_sequence int NOT NULL,
    script_name nvarchar(260) NOT NULL,
    script_sha256 char(64) NOT NULL,
    started_at_utc datetime2(0) NOT NULL,
    completed_at_utc datetime2(0) NULL,
    status varchar(20) NOT NULL,
    CONSTRAINT pk_executed_script_registry PRIMARY KEY (script_sequence, script_name)
);
GO

BULK INSERT raw.cms_provider
FROM '$(ProviderPath)'
WITH (FORMAT = 'CSV', FIELDQUOTE = '"', FIRSTROW = 2, ROWTERMINATOR = '0x0a', TABLOCK, MAXERRORS = 0);
GO
BULK INSERT raw.cms_hospital
FROM '$(HospitalPath)'
WITH (FORMAT = 'CSV', FIELDQUOTE = '"', FIRSTROW = 2, ROWTERMINATOR = '0x0a', TABLOCK, MAXERRORS = 0);
GO
