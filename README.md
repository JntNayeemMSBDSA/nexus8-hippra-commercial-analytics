# HIPPRA Commercial Analytics Reconstruction

## The business problem

During my Nexus 8 internship, I needed a defensible way to answer three linked questions for HIPPRA: how large the reachable provider and hospital markets were, how the product compared with established healthcare professional platforms, and how different pricing choices could change a 36 month commercial outlook. The original work was not available as a reproducible public project, so I rebuilt it from pinned CMS files, approved HIPPRA definitions, dated public competitor evidence, and clearly labeled synthetic assumptions.

## What I was responsible for

I reconstructed the full analytical chain in Microsoft SQL Server. I loaded and preserved 1,296,739 CMS provider rows with all 81 source columns and 5,432 hospital rows with all 38 source columns. I then profiled identifiers and missingness, mapped specialties and locations, sized provider and hospital markets separately, created a competitor evidence matrix, governed 38 assumptions, tested ten materially different pricing strategies, and ran conservative, base, and growth forecasts for every strategy across months 1 through 36.

![Provider market by specialty](charts/provider_market_by_specialty.svg)

## Why the data was difficult

The provider file is a billing-based CMS snapshot, not a census of every US clinician. Source rows and distinct NPIs are different measures. Provider types also mix physicians, advanced practice clinicians, allied health professionals, organizations, and suppliers. Locations include standard US states, territories, military addresses, foreign values, and unresolved records. The hospital file uses Facility ID as its analytical identifier, and missing ratings must stay missing rather than becoming zero. I kept provider and hospital units separate throughout the model.

## Why I used SQL Server

The resume claim specifically names SQL Server, so the headline work had to execute there. The project creates raw, staging, reference, mart, commercial, forecast, and QA schemas. SQL Server performs the raw CSV loads, cleaning, market aggregation, scenario expansion, monthly roll forwards, sensitivity runs, and acceptance tests. Python only supervises execution, exports aggregated SQL results, renders deterministic SVG charts, and verifies the public repository.

## Market definitions

Provider broad TAM is 1,296,739 distinct syntactically valid NPIs observed in the pinned CMS file. It is not labeled as every US clinician. Provider SAM is 957,274 domestic physician, nurse practitioner, and physician assistant NPIs under the approved national target definition, with no additional specialty or activity minimum. Provider SOM is the month 36 paid subscriber result from each forecast, capped by provider SAM and driven by leads, trials, conversion, reactivation, and churn.

Hospital broad TAM is 5,432 distinct Facility IDs. Hospital SAM is 5,366 domestic hospitals because the approved definition includes every certified hospital type and ownership category. Enterprise SOM is the month 36 active client result, capped by hospital SAM and driven by enterprise leads, qualification, proposals, win rate, sales cycle, implementation delay, and activation capacity.

![Provider market by state](charts/provider_market_by_state.svg)

![Hospital market by type](charts/hospital_market_by_type.svg)

## Competitor comparison

I compared HIPPRA with Doximity, Figure 1, and Sermo across access, eligibility, collaboration, expert interaction, communication, education, clinical-trial content, networking, enterprise controls, security, support, and price publication. Doximity published a current Pro price in the bounded official-page review. Figure 1 and Sermo did not publish a paid member price in that pass, so those prices remain null. The archive provider rate-limited the near-cutoff lookup, which is recorded explicitly. Current observations were not backdated.

![Competitor feature comparison](charts/competitor_feature_comparison.svg)

## Assumptions and pricing scenarios

No official HIPPRA price was approved in the source contract. I therefore treated every model price as a synthetic reconstruction value. Each assumption records three case values, provenance, rationale, confidence, effective date, and a synthetic flag. The ten scenarios change actual price, trial, conversion, packaging, feature access, or enterprise contract mechanics: current-tier baseline, lower entry, stronger premium, annual prepayment, expanded trial, freemium acquisition, specialty package, per-seat enterprise, platform-fee enterprise, and hybrid monetization.

![Ten pricing scenarios](charts/ten_scenario_comparison.svg)

## How the 36 month forecasts work

Each of the ten pricing scenarios runs under conservative, base, and growth cases, producing 30 combinations and exactly 1,080 scenario-case-month rows. The individual roll forward tracks beginning subscribers, leads, trials, new paid subscribers, reactivations, churn, upgrades, downgrades, plan allocation, ending subscribers, and plan-level recurring revenue. The enterprise roll forward tracks leads, qualified opportunities, proposals, sales and implementation lags, new clients, renewals, churn, active clients, seats, recurring revenue, and one-time implementation fees.

For the current-tier base reconstruction, total 36 month modeled revenue is $1,864,227, month 36 MRR is $118,862, month 36 paid subscribers are 1,272, and month 36 enterprise clients are 25.3. These are scenario outputs, not observed company performance. Among base-case strategies, Specialty-focused package produces the highest modeled 36 month revenue at $2,450,728.

![Conservative, base, and growth forecast](charts/three_case_forecast.svg)

## Sensitivity and recommendation

The largest absolute revenue movements in the one-variable-at-a-time tests are trial to paid conversion rate (+12.1%), trial to paid conversion rate (-12.1%), basic monthly list price (+12.1%). This points to a practical order of operations: validate acquisition and retention behavior before treating any high-price forecast as decision-ready, run a controlled pilot to estimate conversion and churn, and negotiate enterprise packaging only after sales-cycle and contract-size evidence exists.

![Sensitivity ranking](charts/sensitivity_ranking.svg)

## Limitations

This is an independent technical reconstruction. CMS billing data does not cover all addressable clinicians. Facility ID is not always the same as a physical campus or health system. Competitor pages can change, and the historical archive lookup was unavailable during the bounded evidence pass. HIPPRA prices and most commercial inputs are synthetic scenarios because approved company values were unavailable. The SQL Server Linux image ran in an x86-64 development VM on Apple silicon, which is not presented as a production-supported Microsoft deployment.

## Reproduce the analysis

1. Install Docker, SQL Server 2022 Developer, Python 3, Git, and the GitHub CLI.
2. Copy `config/project.example.json` to a private local configuration and point it to the pinned CMS files.
3. Store the SQL Server password outside the repository.
4. Run `src/runner.py preflight`, then `src/runner.py run`.
5. Review `RESUME_BULLET_CERTIFICATION.json` and the machine-readable QA before using the resume claim.

## Evidence labels

Internship facts describe my responsibility and the business question. Observed public data includes the pinned CMS snapshots and dated official competitor pages. Reconstructed implementation includes the SQL Server schemas, mappings, scenario engine, QA, and publication workflow in this repository. Synthetic assumptions are clearly marked and must not be described as actual HIPPRA performance, approved prices, or company outcomes.
