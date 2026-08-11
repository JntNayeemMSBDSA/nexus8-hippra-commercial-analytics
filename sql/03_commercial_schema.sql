:setvar DatabaseName "HippraCommercialAnalytics"
USE [$(DatabaseName)];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
GO

DROP PROCEDURE IF EXISTS forecast.usp_run_projection;
DROP FUNCTION IF EXISTS commercial.fn_assumption_value;
DROP TABLE IF EXISTS forecast.scenario_case_summary;
DROP TABLE IF EXISTS forecast.sensitivity_result;
DROP TABLE IF EXISTS forecast.sensitivity_monthly;
DROP TABLE IF EXISTS forecast.monthly_summary;
DROP TABLE IF EXISTS forecast.enterprise_monthly;
DROP TABLE IF EXISTS forecast.individual_plan_monthly;
DROP TABLE IF EXISTS forecast.individual_monthly;
DROP TABLE IF EXISTS forecast.forecast_case;
DROP TABLE IF EXISTS commercial.pricing_scenario;
DROP TABLE IF EXISTS commercial.assumption;
DROP TABLE IF EXISTS commercial.competitor_observation;
GO

CREATE TABLE commercial.competitor_observation (
    product varchar(40) NOT NULL PRIMARY KEY,
    source_url nvarchar(1000) NOT NULL,
    page_title nvarchar(300) NOT NULL,
    observation_date date NOT NULL,
    archive_date date NULL,
    archive_status varchar(100) NOT NULL,
    evidence_note nvarchar(2000) NOT NULL,
    confidence varchar(20) NOT NULL,
    free_access bit NULL,
    published_individual_price decimal(12,2) NULL,
    annual_price decimal(12,2) NULL,
    free_trial bit NULL,
    professional_eligibility bit NULL,
    case_collaboration bit NULL,
    expert_interaction bit NULL,
    secure_communication bit NULL,
    education bit NULL,
    clinical_trial_content bit NULL,
    professional_networking bit NULL,
    enterprise_offering bit NULL,
    administrative_controls bit NULL,
    institutional_security bit NULL,
    support bit NULL,
    published_price_status varchar(100) NOT NULL,
    contact_sales_status varchar(100) NOT NULL
);
GO

CREATE TABLE commercial.assumption (
    assumption_id char(4) NOT NULL PRIMARY KEY,
    category varchar(60) NOT NULL,
    definition nvarchar(500) NOT NULL,
    unit varchar(60) NOT NULL,
    conservative_value float NOT NULL,
    base_value float NOT NULL,
    growth_value float NOT NULL,
    source_type varchar(60) NOT NULL,
    source_reference nvarchar(500) NOT NULL,
    rationale nvarchar(1000) NOT NULL,
    confidence varchar(20) NOT NULL,
    effective_date date NOT NULL,
    synthetic_flag bit NOT NULL
);
GO

CREATE TABLE commercial.pricing_scenario (
    scenario_id char(3) NOT NULL PRIMARY KEY,
    scenario_name nvarchar(100) NOT NULL UNIQUE,
    individual_price_modifier float NOT NULL,
    trial_days int NOT NULL,
    conversion_modifier float NOT NULL,
    lead_modifier float NOT NULL,
    premium_mix_shift float NOT NULL,
    annual_discount_override float NULL,
    enterprise_model varchar(30) NOT NULL,
    enterprise_seat_price_modifier float NOT NULL,
    platform_fee_modifier float NOT NULL,
    feature_access_rule nvarchar(500) NOT NULL
);
GO

CREATE TABLE forecast.forecast_case (
    case_id varchar(20) NOT NULL PRIMARY KEY,
    case_name varchar(20) NOT NULL UNIQUE,
    value_column varchar(30) NOT NULL
);
INSERT forecast.forecast_case VALUES
('C_CONSERVATIVE','Conservative','conservative_value'),
('C_BASE','Base','base_value'),
('C_GROWTH','Growth','growth_value');
GO

CREATE OR ALTER FUNCTION commercial.fn_assumption_value(@assumption_id char(4), @case_id varchar(20))
RETURNS float
AS
BEGIN
    DECLARE @v float;
    SELECT @v = CASE @case_id
        WHEN 'C_CONSERVATIVE' THEN conservative_value
        WHEN 'C_BASE' THEN base_value
        WHEN 'C_GROWTH' THEN growth_value
        ELSE NULL END
    FROM commercial.assumption WHERE assumption_id=@assumption_id;
    RETURN @v;
END;
GO

CREATE TABLE forecast.individual_monthly (
    scenario_id char(3) NOT NULL,
    case_id varchar(20) NOT NULL,
    month_number tinyint NOT NULL,
    beginning_subscribers decimal(20,4) NOT NULL,
    leads decimal(20,4) NOT NULL,
    trials decimal(20,4) NOT NULL,
    new_paid_subscribers decimal(20,4) NOT NULL,
    reactivations decimal(20,4) NOT NULL,
    churned_subscribers decimal(20,4) NOT NULL,
    upgrades decimal(20,4) NOT NULL,
    downgrades decimal(20,4) NOT NULL,
    ending_subscribers decimal(20,4) NOT NULL,
    recurring_revenue decimal(20,4) NOT NULL,
    CONSTRAINT pk_individual_monthly PRIMARY KEY(scenario_id,case_id,month_number)
);
GO
CREATE TABLE forecast.individual_plan_monthly (
    scenario_id char(3) NOT NULL,
    case_id varchar(20) NOT NULL,
    month_number tinyint NOT NULL,
    plan_name varchar(20) NOT NULL,
    subscriber_count decimal(20,4) NOT NULL,
    effective_monthly_price decimal(20,4) NOT NULL,
    recurring_revenue decimal(20,4) NOT NULL,
    CONSTRAINT pk_individual_plan_monthly PRIMARY KEY(scenario_id,case_id,month_number,plan_name)
);
GO
CREATE TABLE forecast.enterprise_monthly (
    scenario_id char(3) NOT NULL,
    case_id varchar(20) NOT NULL,
    month_number tinyint NOT NULL,
    leads decimal(20,4) NOT NULL,
    qualified_opportunities decimal(20,4) NOT NULL,
    proposals decimal(20,4) NOT NULL,
    sales_cycle_lag_months int NOT NULL,
    implementation_lag_months int NOT NULL,
    beginning_active_clients decimal(20,4) NOT NULL,
    new_clients decimal(20,4) NOT NULL,
    renewed_clients decimal(20,4) NOT NULL,
    churned_clients decimal(20,4) NOT NULL,
    active_clients decimal(20,4) NOT NULL,
    average_seats decimal(20,4) NOT NULL,
    recurring_revenue decimal(20,4) NOT NULL,
    implementation_fees decimal(20,4) NOT NULL,
    CONSTRAINT pk_enterprise_monthly PRIMARY KEY(scenario_id,case_id,month_number)
);
GO
CREATE TABLE forecast.monthly_summary (
    scenario_id char(3) NOT NULL,
    case_id varchar(20) NOT NULL,
    month_number tinyint NOT NULL,
    individual_recurring_revenue decimal(20,4) NOT NULL,
    enterprise_recurring_revenue decimal(20,4) NOT NULL,
    implementation_fee_revenue decimal(20,4) NOT NULL,
    mrr decimal(20,4) NOT NULL,
    arr decimal(20,4) NOT NULL,
    total_revenue decimal(20,4) NOT NULL,
    individual_arpu decimal(20,4) NULL,
    cac decimal(20,4) NULL,
    approximate_ltv decimal(20,4) NULL,
    contribution_margin decimal(20,4) NOT NULL,
    operating_result decimal(20,4) NOT NULL,
    cumulative_operating_result decimal(20,4) NOT NULL,
    monthly_break_even bit NOT NULL,
    cumulative_break_even bit NOT NULL,
    individual_revenue_share decimal(20,8) NULL,
    enterprise_revenue_share decimal(20,8) NULL,
    ending_subscribers decimal(20,4) NOT NULL,
    active_enterprise_clients decimal(20,4) NOT NULL,
    CONSTRAINT pk_monthly_summary PRIMARY KEY(scenario_id,case_id,month_number)
);
GO
CREATE TABLE forecast.sensitivity_monthly (
    sensitivity_id varchar(40) NOT NULL,
    assumption_id char(4) NOT NULL,
    multiplier float NOT NULL,
    month_number tinyint NOT NULL,
    total_revenue decimal(20,4) NOT NULL,
    mrr decimal(20,4) NOT NULL,
    operating_result decimal(20,4) NOT NULL,
    ending_subscribers decimal(20,4) NOT NULL,
    active_enterprise_clients decimal(20,4) NOT NULL,
    CONSTRAINT pk_sensitivity_monthly PRIMARY KEY(sensitivity_id,month_number)
);
GO
CREATE TABLE forecast.sensitivity_result (
    sensitivity_id varchar(40) NOT NULL PRIMARY KEY,
    assumption_id char(4) NOT NULL,
    assumption_name nvarchar(500) NOT NULL,
    multiplier float NOT NULL,
    total_36_month_revenue decimal(20,4) NOT NULL,
    month_36_mrr decimal(20,4) NOT NULL,
    total_operating_result decimal(20,4) NOT NULL,
    revenue_change_from_base decimal(20,4) NOT NULL,
    revenue_change_percent decimal(20,8) NULL
);
GO
