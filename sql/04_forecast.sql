:setvar DatabaseName "HippraCommercialAnalytics"
USE [$(DatabaseName)];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
GO

DROP TABLE IF EXISTS forecast.scenario_case_summary;
DELETE FROM forecast.sensitivity_result;
DELETE FROM forecast.sensitivity_monthly;
DELETE FROM forecast.monthly_summary;
DELETE FROM forecast.enterprise_monthly;
DELETE FROM forecast.individual_plan_monthly;
DELETE FROM forecast.individual_monthly;
DELETE FROM qa.test_result WHERE test_name IN (
  'assumption_count_at_least_25','exactly_ten_pricing_scenarios','exactly_three_forecast_cases','forecast_1080_rows',
  'all_combinations_have_36_months','individual_rollforward_reconciles','enterprise_rollforward_reconciles',
  'no_negative_balances','recurring_and_one_time_separate','sensitivity_results_exist','competitor_coverage',
  'unpublished_competitor_prices_remain_null','rate_assumptions_valid','plan_mix_sums_to_one'
);
GO

CREATE OR ALTER PROCEDURE forecast.usp_run_projection
    @scenario_id char(3),
    @case_id varchar(20),
    @sensitivity_id varchar(40)=NULL,
    @override_assumption_id char(4)=NULL,
    @override_multiplier float=1.0
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE
      @lead0 float=commercial.fn_assumption_value('A001',@case_id),
      @lead_growth float=commercial.fn_assumption_value('A002',@case_id),
      @trial_rate float=commercial.fn_assumption_value('A003',@case_id),
      @trial_days float=commercial.fn_assumption_value('A004',@case_id),
      @conversion float=commercial.fn_assumption_value('A005',@case_id),
      @reactivation float=commercial.fn_assumption_value('A006',@case_id),
      @churn float=commercial.fn_assumption_value('A007',@case_id),
      @upgrade float=commercial.fn_assumption_value('A008',@case_id),
      @downgrade float=commercial.fn_assumption_value('A009',@case_id),
      @mix_basic float=commercial.fn_assumption_value('A010',@case_id),
      @mix_pro float=commercial.fn_assumption_value('A011',@case_id),
      @mix_premium float=commercial.fn_assumption_value('A012',@case_id),
      @price_basic float=commercial.fn_assumption_value('A013',@case_id),
      @price_pro float=commercial.fn_assumption_value('A014',@case_id),
      @price_premium float=commercial.fn_assumption_value('A015',@case_id),
      @annual_discount float=commercial.fn_assumption_value('A016',@case_id),
      @annual_adoption float=commercial.fn_assumption_value('A017',@case_id),
      @payment_rate float=commercial.fn_assumption_value('A018',@case_id),
      @marketing float=commercial.fn_assumption_value('A019',@case_id),
      @target_cac float=commercial.fn_assumption_value('A020',@case_id),
      @ent_lead0 float=commercial.fn_assumption_value('A021',@case_id),
      @qualification float=commercial.fn_assumption_value('A022',@case_id),
      @proposal_rate float=commercial.fn_assumption_value('A023',@case_id),
      @win_rate float=commercial.fn_assumption_value('A024',@case_id),
      @sales_cycle float=commercial.fn_assumption_value('A025',@case_id),
      @implementation_lag float=commercial.fn_assumption_value('A026',@case_id),
      @avg_seats float=commercial.fn_assumption_value('A027',@case_id),
      @seat_price float=commercial.fn_assumption_value('A028',@case_id),
      @platform_fee float=commercial.fn_assumption_value('A029',@case_id),
      @implementation_fee float=commercial.fn_assumption_value('A030',@case_id),
      @enterprise_churn float=commercial.fn_assumption_value('A031',@case_id),
      @enterprise_expansion float=commercial.fn_assumption_value('A032',@case_id),
      @cloud_cost float=commercial.fn_assumption_value('A033',@case_id),
      @support_cost float=commercial.fn_assumption_value('A034',@case_id),
      @onboarding_cost float=commercial.fn_assumption_value('A035',@case_id),
      @commission float=commercial.fn_assumption_value('A036',@case_id),
      @fixed_opex float=commercial.fn_assumption_value('A037',@case_id),
      @enterprise_capacity float=commercial.fn_assumption_value('A038',@case_id);

    IF @override_assumption_id='A002' SET @lead_growth=@lead_growth*@override_multiplier;
    IF @override_assumption_id='A005' SET @conversion=@conversion*@override_multiplier;
    IF @override_assumption_id='A007' SET @churn=@churn*@override_multiplier;
    IF @override_assumption_id='A013' BEGIN SET @price_basic=@price_basic*@override_multiplier; SET @price_pro=@price_pro*@override_multiplier; SET @price_premium=@price_premium*@override_multiplier; END;
    IF @override_assumption_id='A024' SET @win_rate=@win_rate*@override_multiplier;
    IF @override_assumption_id='A025' SET @sales_cycle=@sales_cycle*@override_multiplier;
    IF @override_assumption_id='A027' SET @avg_seats=@avg_seats*@override_multiplier;
    IF @override_assumption_id='A037' SET @fixed_opex=@fixed_opex*@override_multiplier;

    DECLARE @price_mod float,@scenario_trial int,@conversion_mod float,@lead_mod float,@premium_shift float,
      @discount_override float,@enterprise_model varchar(30),@seat_mod float,@platform_mod float;
    SELECT @price_mod=individual_price_modifier,@scenario_trial=trial_days,@conversion_mod=conversion_modifier,
      @lead_mod=lead_modifier,@premium_shift=premium_mix_shift,@discount_override=annual_discount_override,
      @enterprise_model=enterprise_model,@seat_mod=enterprise_seat_price_modifier,@platform_mod=platform_fee_modifier
    FROM commercial.pricing_scenario WHERE scenario_id=@scenario_id;

    SET @trial_days=@scenario_trial;
    SET @conversion=CASE WHEN @conversion*@conversion_mod>1 THEN 1 ELSE @conversion*@conversion_mod END;
    SET @lead0=@lead0*@lead_mod;
    SET @annual_discount=COALESCE(@discount_override,@annual_discount);
    SET @mix_basic=@mix_basic-(@premium_shift*0.60);
    SET @mix_pro=@mix_pro-(@premium_shift*0.40);
    SET @mix_premium=@mix_premium+@premium_shift;
    DECLARE @mix_total float=@mix_basic+@mix_pro+@mix_premium;
    SET @mix_basic=@mix_basic/@mix_total; SET @mix_pro=@mix_pro/@mix_total; SET @mix_premium=@mix_premium/@mix_total;
    SET @price_basic=@price_basic*@price_mod; SET @price_pro=@price_pro*@price_mod; SET @price_premium=@price_premium*@price_mod;
    SET @seat_price=@seat_price*@seat_mod; SET @platform_fee=@platform_fee*@platform_mod;

    IF @sensitivity_id IS NULL
    BEGIN
      DELETE forecast.individual_plan_monthly WHERE scenario_id=@scenario_id AND case_id=@case_id;
      DELETE forecast.individual_monthly WHERE scenario_id=@scenario_id AND case_id=@case_id;
      DELETE forecast.enterprise_monthly WHERE scenario_id=@scenario_id AND case_id=@case_id;
      DELETE forecast.monthly_summary WHERE scenario_id=@scenario_id AND case_id=@case_id;
    END
    ELSE DELETE forecast.sensitivity_monthly WHERE sensitivity_id=@sensitivity_id;

    DECLARE @month int=1,@begin_sub float=0,@ending_sub float=0,@begin_ent float=0,@ending_ent float=0,@cum_operating float=0;
    WHILE @month<=36
    BEGIN
      DECLARE @leads float=@lead0*POWER(1+@lead_growth,@month-1);
      DECLARE @trials float=@leads*@trial_rate;
      DECLARE @new_paid float=CASE WHEN @month>CEILING(@trial_days/30.0) THEN @trials*@conversion ELSE 0 END;
      DECLARE @reactivated float=@begin_sub*@reactivation;
      DECLARE @churned float=@begin_sub*@churn;
      DECLARE @upgrades float=@begin_sub*@upgrade;
      DECLARE @downgrades float=@begin_sub*@downgrade;
      SET @ending_sub=CASE WHEN @begin_sub+@new_paid+@reactivated-@churned<0 THEN 0 ELSE @begin_sub+@new_paid+@reactivated-@churned END;
      DECLARE @annual_factor float=1-(@annual_adoption*@annual_discount);
      DECLARE @basic_price float=@price_basic*@annual_factor,@pro_price float=@price_pro*@annual_factor,@premium_price float=@price_premium*@annual_factor;
      DECLARE @basic_sub float=@ending_sub*@mix_basic,@pro_sub float=@ending_sub*@mix_pro,@premium_sub float=@ending_sub*@mix_premium;
      DECLARE @individual_recurring float=(@basic_sub*@basic_price)+(@pro_sub*@pro_price)+(@premium_sub*@premium_price);

      DECLARE @ent_leads float=@ent_lead0*POWER(1+@lead_growth,@month-1);
      DECLARE @qualified float=@ent_leads*@qualification;
      DECLARE @proposals float=@qualified*@proposal_rate;
      DECLARE @total_lag int=CEILING(@sales_cycle)+CEILING(@implementation_lag),@new_clients float=0;
      IF @month>@total_lag
      BEGIN
        DECLARE @lagged_leads float=@ent_lead0*POWER(1+@lead_growth,@month-@total_lag-1);
        SET @new_clients=@lagged_leads*@qualification*@proposal_rate*@win_rate;
        IF @new_clients>@enterprise_capacity SET @new_clients=@enterprise_capacity;
      END;
      DECLARE @ent_churned float=@begin_ent*@enterprise_churn;
      DECLARE @renewed float=@begin_ent-@ent_churned;
      SET @ending_ent=CASE WHEN @renewed+@new_clients<0 THEN 0 ELSE @renewed+@new_clients END;
      DECLARE @expanded_seats float=@avg_seats*POWER(1+@enterprise_expansion,@month-1);
      DECLARE @contract_mrr float=CASE @enterprise_model WHEN 'PER_SEAT' THEN @expanded_seats*@seat_price WHEN 'PLATFORM_FEE' THEN @platform_fee ELSE (@expanded_seats*@seat_price)+@platform_fee END;
      DECLARE @enterprise_recurring float=@ending_ent*@contract_mrr;
      DECLARE @one_time float=@new_clients*@implementation_fee;
      DECLARE @mrr float=@individual_recurring+@enterprise_recurring;
      DECLARE @revenue float=@mrr+@one_time;
      DECLARE @variable_cost float=(@ending_sub*(@cloud_cost+@support_cost))+(@new_clients*@onboarding_cost)+(@revenue*@payment_rate)+((@new_paid*((@basic_price*@mix_basic)+(@pro_price*@mix_pro)+(@premium_price*@mix_premium))+@one_time)*@commission);
      DECLARE @contribution float=@revenue-@variable_cost;
      DECLARE @operating float=@contribution-@fixed_opex-@marketing;
      SET @cum_operating=@cum_operating+@operating;
      DECLARE @arpu float=CASE WHEN @ending_sub>0 THEN @individual_recurring/@ending_sub ELSE NULL END;
      DECLARE @cac float=CASE WHEN @new_paid>0 THEN @marketing/@new_paid ELSE NULL END;
      DECLARE @ltv float=CASE WHEN @churn>0 AND @arpu>@cloud_cost+@support_cost THEN (@arpu-@cloud_cost-@support_cost)/@churn ELSE NULL END;

      IF @sensitivity_id IS NULL
      BEGIN
        INSERT forecast.individual_monthly VALUES(@scenario_id,@case_id,@month,@begin_sub,@leads,@trials,@new_paid,@reactivated,@churned,@upgrades,@downgrades,@ending_sub,@individual_recurring);
        INSERT forecast.individual_plan_monthly VALUES
          (@scenario_id,@case_id,@month,'Basic',@basic_sub,@basic_price,@basic_sub*@basic_price),
          (@scenario_id,@case_id,@month,'Professional',@pro_sub,@pro_price,@pro_sub*@pro_price),
          (@scenario_id,@case_id,@month,'Premium',@premium_sub,@premium_price,@premium_sub*@premium_price);
        INSERT forecast.enterprise_monthly VALUES(@scenario_id,@case_id,@month,@ent_leads,@qualified,@proposals,CEILING(@sales_cycle),CEILING(@implementation_lag),@begin_ent,@new_clients,@renewed,@ent_churned,@ending_ent,@expanded_seats,@enterprise_recurring,@one_time);
        INSERT forecast.monthly_summary VALUES(@scenario_id,@case_id,@month,@individual_recurring,@enterprise_recurring,@one_time,@mrr,@mrr*12,@revenue,@arpu,@cac,@ltv,@contribution,@operating,@cum_operating,CASE WHEN @operating>=0 THEN 1 ELSE 0 END,CASE WHEN @cum_operating>=0 THEN 1 ELSE 0 END,CASE WHEN @revenue>0 THEN @individual_recurring/@revenue ELSE NULL END,CASE WHEN @revenue>0 THEN (@enterprise_recurring+@one_time)/@revenue ELSE NULL END,@ending_sub,@ending_ent);
      END
      ELSE
        INSERT forecast.sensitivity_monthly VALUES(@sensitivity_id,@override_assumption_id,@override_multiplier,@month,@revenue,@mrr,@operating,@ending_sub,@ending_ent);

      SET @begin_sub=@ending_sub; SET @begin_ent=@ending_ent; SET @month=@month+1;
    END;
END;
GO

DECLARE @scenario char(3),@case varchar(20);
DECLARE model_cursor CURSOR LOCAL FAST_FORWARD FOR SELECT scenario_id,case_id FROM commercial.pricing_scenario CROSS JOIN forecast.forecast_case ORDER BY scenario_id,case_id;
OPEN model_cursor; FETCH NEXT FROM model_cursor INTO @scenario,@case;
WHILE @@FETCH_STATUS=0
BEGIN
  EXEC forecast.usp_run_projection @scenario_id=@scenario,@case_id=@case;
  FETCH NEXT FROM model_cursor INTO @scenario,@case;
END;
CLOSE model_cursor; DEALLOCATE model_cursor;
GO

DECLARE @sid varchar(40),@aid char(4),@mult float;
DECLARE sensitivity_cursor CURSOR LOCAL FAST_FORWARD FOR
SELECT CONCAT(assumption_id,'_',CASE WHEN multiplier<1 THEN 'LOW' ELSE 'HIGH' END),assumption_id,multiplier
FROM (VALUES('A002',0.8),('A002',1.2),('A005',0.8),('A005',1.2),('A007',0.8),('A007',1.2),('A013',0.8),('A013',1.2),('A024',0.8),('A024',1.2),('A025',0.8),('A025',1.2),('A027',0.8),('A027',1.2),('A037',0.8),('A037',1.2))v(assumption_id,multiplier);
OPEN sensitivity_cursor; FETCH NEXT FROM sensitivity_cursor INTO @sid,@aid,@mult;
WHILE @@FETCH_STATUS=0
BEGIN
  EXEC forecast.usp_run_projection @scenario_id='S01',@case_id='C_BASE',@sensitivity_id=@sid,@override_assumption_id=@aid,@override_multiplier=@mult;
  FETCH NEXT FROM sensitivity_cursor INTO @sid,@aid,@mult;
END;
CLOSE sensitivity_cursor; DEALLOCATE sensitivity_cursor;
GO

DECLARE @base_revenue decimal(20,4)=(SELECT SUM(total_revenue) FROM forecast.monthly_summary WHERE scenario_id='S01' AND case_id='C_BASE');
INSERT forecast.sensitivity_result
SELECT s.sensitivity_id,s.assumption_id,a.definition,MAX(s.multiplier),SUM(s.total_revenue),MAX(CASE WHEN s.month_number=36 THEN s.mrr END),SUM(s.operating_result),SUM(s.total_revenue)-@base_revenue,
  CASE WHEN @base_revenue<>0 THEN (SUM(s.total_revenue)-@base_revenue)/@base_revenue ELSE NULL END
FROM forecast.sensitivity_monthly s JOIN commercial.assumption a ON a.assumption_id=s.assumption_id
GROUP BY s.sensitivity_id,s.assumption_id,a.definition;
GO

CREATE TABLE forecast.scenario_case_summary (
    scenario_id char(3) NOT NULL,
    scenario_name nvarchar(100) NOT NULL,
    case_id varchar(20) NOT NULL,
    case_name varchar(20) NOT NULL,
    total_36_month_revenue decimal(20,4) NOT NULL,
    month_36_mrr decimal(20,4) NOT NULL,
    month_36_arr decimal(20,4) NOT NULL,
    month_36_subscribers decimal(20,4) NOT NULL,
    month_36_enterprise_clients decimal(20,4) NOT NULL,
    total_operating_result decimal(20,4) NOT NULL,
    monthly_break_even_month tinyint NULL,
    cumulative_break_even_month tinyint NULL,
    provider_som decimal(20,4) NOT NULL,
    hospital_enterprise_som decimal(20,4) NOT NULL,
    CONSTRAINT pk_scenario_case_summary PRIMARY KEY(scenario_id,case_id)
);
INSERT forecast.scenario_case_summary
SELECT m.scenario_id,p.scenario_name,m.case_id,c.case_name,SUM(m.total_revenue),MAX(CASE WHEN month_number=36 THEN m.mrr END),MAX(CASE WHEN month_number=36 THEN m.arr END),MAX(CASE WHEN month_number=36 THEN m.ending_subscribers END),MAX(CASE WHEN month_number=36 THEN m.active_enterprise_clients END),SUM(m.operating_result),MIN(CASE WHEN m.monthly_break_even=1 THEN month_number END),MIN(CASE WHEN m.cumulative_break_even=1 THEN month_number END),
  CASE WHEN MAX(CASE WHEN month_number=36 THEN m.ending_subscribers END)>(SELECT metric_value FROM mart.market_metric WHERE market_unit='PROVIDER' AND metric_name='RULE_BASED_SAM') THEN (SELECT metric_value FROM mart.market_metric WHERE market_unit='PROVIDER' AND metric_name='RULE_BASED_SAM') ELSE MAX(CASE WHEN month_number=36 THEN m.ending_subscribers END) END,
  CASE WHEN MAX(CASE WHEN month_number=36 THEN m.active_enterprise_clients END)>(SELECT metric_value FROM mart.market_metric WHERE market_unit='HOSPITAL' AND metric_name='RULE_BASED_SAM') THEN (SELECT metric_value FROM mart.market_metric WHERE market_unit='HOSPITAL' AND metric_name='RULE_BASED_SAM') ELSE MAX(CASE WHEN month_number=36 THEN m.active_enterprise_clients END) END
FROM forecast.monthly_summary m JOIN commercial.pricing_scenario p ON p.scenario_id=m.scenario_id JOIN forecast.forecast_case c ON c.case_id=m.case_id
GROUP BY m.scenario_id,p.scenario_name,m.case_id,c.case_name;
GO

INSERT qa.test_result(test_name,severity,passed,observed_value,expected_value) VALUES
('assumption_count_at_least_25','CRITICAL',CASE WHEN (SELECT COUNT(*) FROM commercial.assumption)>=25 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM commercial.assumption)),'at least 25'),
('exactly_ten_pricing_scenarios','CRITICAL',CASE WHEN (SELECT COUNT(*) FROM commercial.pricing_scenario)=10 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM commercial.pricing_scenario)),'10'),
('exactly_three_forecast_cases','CRITICAL',CASE WHEN (SELECT COUNT(*) FROM forecast.forecast_case)=3 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM forecast.forecast_case)),'3'),
('forecast_1080_rows','CRITICAL',CASE WHEN (SELECT COUNT(*) FROM forecast.monthly_summary)=1080 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM forecast.monthly_summary)),'1080'),
('all_combinations_have_36_months','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM forecast.monthly_summary GROUP BY scenario_id,case_id HAVING COUNT(*)<>36 OR MIN(month_number)<>1 OR MAX(month_number)<>36) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM (SELECT scenario_id,case_id FROM forecast.monthly_summary GROUP BY scenario_id,case_id HAVING COUNT(*)<>36 OR MIN(month_number)<>1 OR MAX(month_number)<>36)x)),'0 invalid combinations'),
('individual_rollforward_reconciles','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM forecast.individual_monthly WHERE ABS(ending_subscribers-(beginning_subscribers+new_paid_subscribers+reactivations-churned_subscribers))>0.01) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM forecast.individual_monthly WHERE ABS(ending_subscribers-(beginning_subscribers+new_paid_subscribers+reactivations-churned_subscribers))>0.01)),'0'),
('enterprise_rollforward_reconciles','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM forecast.enterprise_monthly WHERE ABS(active_clients-(beginning_active_clients+new_clients-churned_clients))>0.01) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM forecast.enterprise_monthly WHERE ABS(active_clients-(beginning_active_clients+new_clients-churned_clients))>0.01)),'0'),
('no_negative_balances','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM forecast.monthly_summary WHERE ending_subscribers<0 OR active_enterprise_clients<0 OR mrr<0) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM forecast.monthly_summary WHERE ending_subscribers<0 OR active_enterprise_clients<0 OR mrr<0)),'0'),
('recurring_and_one_time_separate','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM forecast.monthly_summary WHERE ABS(total_revenue-(mrr+implementation_fee_revenue))>0.01) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM forecast.monthly_summary WHERE ABS(total_revenue-(mrr+implementation_fee_revenue))>0.01)),'0'),
('sensitivity_results_exist','CRITICAL',CASE WHEN (SELECT COUNT(*) FROM forecast.sensitivity_result)>=16 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM forecast.sensitivity_result)),'at least 16'),
('competitor_coverage','CRITICAL',CASE WHEN (SELECT COUNT(*) FROM commercial.competitor_observation WHERE product IN ('Doximity','Figure 1','Sermo'))=3 THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM commercial.competitor_observation WHERE product IN ('Doximity','Figure 1','Sermo'))),'3'),
('unpublished_competitor_prices_remain_null','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM commercial.competitor_observation WHERE published_price_status LIKE '%NOT_PUBLISHED%' AND published_individual_price IS NOT NULL) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM commercial.competitor_observation WHERE published_price_status LIKE '%NOT_PUBLISHED%' AND published_individual_price IS NOT NULL)),'0'),
('rate_assumptions_valid','CRITICAL',CASE WHEN NOT EXISTS(SELECT 1 FROM commercial.assumption WHERE unit IN ('rate','share') AND (conservative_value<0 OR conservative_value>1 OR base_value<0 OR base_value>1 OR growth_value<0 OR growth_value>1)) THEN 1 ELSE 0 END,CONVERT(varchar(30),(SELECT COUNT(*) FROM commercial.assumption WHERE unit IN ('rate','share') AND (conservative_value<0 OR conservative_value>1 OR base_value<0 OR base_value>1 OR growth_value<0 OR growth_value>1))),'0'),
('plan_mix_sums_to_one','CRITICAL',CASE WHEN ABS((SELECT SUM(conservative_value) FROM commercial.assumption WHERE assumption_id IN ('A010','A011','A012'))-1)<0.000001 AND ABS((SELECT SUM(base_value) FROM commercial.assumption WHERE assumption_id IN ('A010','A011','A012'))-1)<0.000001 AND ABS((SELECT SUM(growth_value) FROM commercial.assumption WHERE assumption_id IN ('A010','A011','A012'))-1)<0.000001 THEN 1 ELSE 0 END,'three case sums','1 per case');
GO
