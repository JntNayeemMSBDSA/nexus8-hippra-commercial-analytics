# Methodology

The project uses pinned CMS provider and hospital snapshots, versioned HIPPRA decision contracts, and dated official competitor evidence. SQL Server is the analytical system of record. Raw source values are preserved as text. Staging rules classify identifiers, profession, specialty, state, ZIP, and hospital fields without coercing missing or suppressed values to zero.

Provider and hospital markets remain separate. TAM represents distinct observed source identifiers under the stated source limitations. SAM applies the approved target rules. SOM comes from month 36 forecast capacity and is capped by the corresponding SAM.

All commercial values that were not supported by approved evidence are labeled synthetic reconstruction assumptions. Ten pricing strategies change real model mechanics. Each runs under conservative, base, and growth values for 36 months. One-time implementation fees stay outside MRR. Sensitivity varies one major assumption at a time around the current-tier base case.

Publication fails closed if any critical SQL QA, reconciliation, privacy, protected-input, or resume-clause test fails.
