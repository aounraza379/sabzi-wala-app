| rule ID | one-line rule | where expected | absent/contradicted |
|---|---|---|---|
| `D-29` | Ship separate Customer and Seller Flutter applications with linked accounts and role switching (`01` §1.2 overrides 1-app diagram) | `02`, `03`, `04` | contradicted |
| `JRN-03` | Customer and Seller Flutter apps launch the paired separate app via in-app role-switch deep-link (`01a` §3) | `02` (`CJ-05`, `SJ-01`), `03` (`Module 1`), `04` (`§4.2`) | contradicted |
| `FR-CUS-019` | Switch from Customer app to linked separate Seller Flutter application (`01` §27.1) | `02` (`CJ-05`), `03` (`Module 1`), `04` (`§4.2`) | contradicted |
| `FR-SEL-019` | Switch from Seller app to linked separate Customer Flutter app (`01` §27.2) | `02` (`SJ-01`), `03` (`Module 1`), `04` (`§4.2`) | contradicted |
| `NFR-010` | Separate Customer Flutter app and Seller Flutter app behind versioned API contracts (`01` §28) | `03` (`§6`), `04` (`§2`, `§4.2`) | contradicted |
| `D-04` | Enforce password complexity rules alongside email/password auth (`01` §9) | `03` (`Module 1`, `§6`), `04` (`§4.1`, `§4.2`) | absent |
| `D-27` | Enforce session revocation on password change (`01` §21.1) | `02` (`CJ-05`), `03` (`Module 1`), `04` (`§4.2`) | absent |
| `FR-SEL-018` | Seller views customer ratings and responds directly on complaints/COD disputes (`01` §27.2) | `02` (`SJ-04`), `03` (`Module 7`, `§4`) | absent |
| `PBD-03` | Composite `40% Distance + 35% Rating + 25% Reliability` shop ranking active in MVP (`01a` §2) | `04` (`§3` moves composite ranking to `FYP Stretch`, keeping `distance_km ASC` only in `FYP Mandatory`) | contradicted |
| `PBD-02` | City-wide pickup browsing shows all active Faisalabad sellers (`01a` §2) | `04` (`§5` caps `DistanceScore` `D_max` at `25 km` when `city_wide=true`) | contradicted |
