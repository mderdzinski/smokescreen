# [0.34.0](https://github.com/mderdzinski/smokescreen/compare/v0.33.0...v0.34.0) (2026-12-31)


### Features

* **poll:** recognise "use our web form" and "no records found" broker replies ([#7](https://github.com/mderdzinski/smokescreen/issues/7)) ([84b07fc](https://github.com/mderdzinski/smokescreen/commit/84b07fc01beeaf346b93bad117b3138ef33ee248))

# [0.33.0](https://github.com/mderdzinski/smokescreen/compare/v0.32.1...v0.33.0) (2026-12-31)


### Features

* **poll:** find broker replies that arrive in a new thread by our subject or quoted letter ([#6](https://github.com/mderdzinski/smokescreen/issues/6)) ([fe0eb00](https://github.com/mderdzinski/smokescreen/commit/fe0eb003d64f371ad6a09b031944112690d3ef4e))

## [0.32.1](https://github.com/mderdzinski/smokescreen/compare/v0.32.0...v0.32.1) (2026-12-28)


### Bug Fixes

* **poll:** read every page of the label search instead of only the first 50 messages ([#4](https://github.com/mderdzinski/smokescreen/issues/4)) ([a6cadd4](https://github.com/mderdzinski/smokescreen/commit/a6cadd465acf68aa491186659e16079f2cbfd9c7))

# [0.32.0](https://github.com/mderdzinski/smokescreen/compare/v0.31.0...v0.32.0) (2026-07-09)


### Features

* show state transition timeline in Needs Attention expanded row ([e8e0df0](https://github.com/mderdzinski/smokescreen/commit/e8e0df044aa190a2d28072f85a11d1b08c37da27))

# [0.31.0](https://github.com/mderdzinski/smokescreen/compare/v0.30.3...v0.31.0) (2026-07-09)


### Features

* profile-gap advisory tracks broker-requested fields not in verification profile ([1cf7a1b](https://github.com/mderdzinski/smokescreen/commit/1cf7a1b1c00609edf998f6a160de7c9f03a99f38))

## [0.30.3](https://github.com/mderdzinski/smokescreen/compare/v0.30.2...v0.30.3) (2026-07-08)


### Bug Fixes

* alternate-sender detection keys on current outreach cycle and preserves thread history ([c2be860](https://github.com/mderdzinski/smokescreen/commit/c2be86044e61f42dc30529ab84b1bdf289419b56))

## [0.30.2](https://github.com/mderdzinski/smokescreen/compare/v0.30.1...v0.30.2) (2026-07-08)


### Bug Fixes

* alternate-sender detection filters by date and validates replies ([54a579a](https://github.com/mderdzinski/smokescreen/commit/54a579a6af69dd7603a63ad7252ac0501bdde77e))

## [0.30.1](https://github.com/mderdzinski/smokescreen/compare/v0.30.0...v0.30.1) (2026-07-07)


### Bug Fixes

* classifier reasons about full thread history not just latest broker message ([d394693](https://github.com/mderdzinski/smokescreen/commit/d39469358cbedf98c0cda3229de846c0b88c7cac))

# [0.30.0](https://github.com/mderdzinski/smokescreen/compare/v0.29.0...v0.30.0) (2026-07-07)


### Features

* broaden rescan reclassification affordance ([02844fc](https://github.com/mderdzinski/smokescreen/commit/02844fc19151d12539c3515b996de5d714034e38))

# [0.29.0](https://github.com/mderdzinski/smokescreen/compare/v0.28.6...v0.29.0) (2026-07-07)


### Features

* persist state transition history for record inspection ([6ce6761](https://github.com/mderdzinski/smokescreen/commit/6ce676185dd570890c05a52cfd9f9fef9b90d94f))

## [0.28.6](https://github.com/mderdzinski/smokescreen/compare/v0.28.5...v0.28.6) (2026-07-07)


### Bug Fixes

* poll updates last_message_id after alternate-sender detection ([a85a747](https://github.com/mderdzinski/smokescreen/commit/a85a747a7f689935059b359a1710c50f4cdfb9bf))

## [0.28.5](https://github.com/mderdzinski/smokescreen/compare/v0.28.4...v0.28.5) (2026-07-07)


### Bug Fixes

* broker reply excerpt uses classifier summary and skips boilerplate ([f5ebddc](https://github.com/mderdzinski/smokescreen/commit/f5ebddc1ee28f2b9aa153698b2b8c9143c9e4c11))

## [0.28.4](https://github.com/mderdzinski/smokescreen/compare/v0.28.3...v0.28.4) (2026-07-07)


### Bug Fixes

* complete state machine transitions and poll per-record exception handling ([d7e612e](https://github.com/mderdzinski/smokescreen/commit/d7e612ef5b10622263d598ea961e9c6fdfa19a34))

## [0.28.3](https://github.com/mderdzinski/smokescreen/compare/v0.28.2...v0.28.3) (2026-07-07)


### Bug Fixes

* poll picks up broker replies from alternate senders and new threads ([8c3b9d9](https://github.com/mderdzinski/smokescreen/commit/8c3b9d9dac6d11203d9294eaf7fd11a05030c946))

## [0.28.2](https://github.com/mderdzinski/smokescreen/compare/v0.28.1...v0.28.2) (2026-07-07)


### Bug Fixes

* suppress Windows navbar vertical scroll artifact ([#1](https://github.com/mderdzinski/smokescreen/issues/1)) ([bff1577](https://github.com/mderdzinski/smokescreen/commit/bff1577cc3d07564389944109e5c742f597ec00b))

## [0.28.1](https://github.com/mderdzinski/smokescreen/compare/v0.28.0...v0.28.1) (2026-07-05)


### Bug Fixes

* inspect modal backdrop prevents underlying row content from bleeding through ([b0059c8](https://github.com/mderdzinski/smokescreen/commit/b0059c8d56a4c41cfe50b09b9038b8110ccaf235))

# [0.28.0](https://github.com/mderdzinski/smokescreen/compare/v0.27.4...v0.28.0) (2026-07-04)


### Features

* per-broker inspect affordance with thread link and metadata ([aa94794](https://github.com/mderdzinski/smokescreen/commit/aa94794306b6270e67a29c48a06d86162be68faf))

## [0.27.4](https://github.com/mderdzinski/smokescreen/compare/v0.27.3...v0.27.4) (2026-07-04)


### Bug Fixes

* composer cites CCPA only in rejection rebuttals ([c922efe](https://github.com/mderdzinski/smokescreen/commit/c922efe16d057ff8f49a48dd82c54760f7fedda5))

## [0.27.3](https://github.com/mderdzinski/smokescreen/compare/v0.27.2...v0.27.3) (2026-07-04)


### Bug Fixes

* compact rows show summary only and strip quoted history from broker replies ([35b3a65](https://github.com/mderdzinski/smokescreen/commit/35b3a6518bb08fe38a6b602b848ef632df49b73d))

## [0.27.2](https://github.com/mderdzinski/smokescreen/compare/v0.27.1...v0.27.2) (2026-07-04)


### Bug Fixes

* replace stale Configure brokers link and remove obsolete Setup pages ([cad5288](https://github.com/mderdzinski/smokescreen/commit/cad52887135f5738f38f9482b22252663af84f34))

## [0.27.1](https://github.com/mderdzinski/smokescreen/compare/v0.27.0...v0.27.1) (2026-07-04)


### Bug Fixes

* REJECTED goes to human review with accept or escalate options ([62c3111](https://github.com/mderdzinski/smokescreen/commit/62c3111616110a0c0c44eafa32e0f9d5dc618260))

# [0.27.0](https://github.com/mderdzinski/smokescreen/compare/v0.26.0...v0.27.0) (2026-07-04)


### Features

* hybrid LLM plus template composer for adaptive broker responses ([45ff23f](https://github.com/mderdzinski/smokescreen/commit/45ff23f6252e63d4ea855aa0ddc8ce5023500bb6))

# [0.26.0](https://github.com/mderdzinski/smokescreen/compare/v0.25.7...v0.26.0) (2026-07-04)


### Features

* structured NEEDS_MANUAL reason with expandable details ([fd17679](https://github.com/mderdzinski/smokescreen/commit/fd17679372bcfbe2c54d912bc2a5e399ed4ac4a4))

## [0.25.7](https://github.com/mderdzinski/smokescreen/compare/v0.25.6...v0.25.7) (2026-07-04)


### Bug Fixes

* align classifier documents handling with profile, remove dead composer code ([7397d9a](https://github.com/mderdzinski/smokescreen/commit/7397d9a043f451006afd7efcb14a9bd8d11efe53))

## [0.25.6](https://github.com/mderdzinski/smokescreen/compare/v0.25.5...v0.25.6) (2026-07-04)


### Bug Fixes

* retry on needs attention re-classifies existing thread instead of resetting ([4a7c4bd](https://github.com/mderdzinski/smokescreen/commit/4a7c4bdcdb6f46232fdfd6a72f1ec878747b38dc))

## [0.25.5](https://github.com/mderdzinski/smokescreen/compare/v0.25.4...v0.25.5) (2026-07-04)


### Bug Fixes

* default artifact image variables ([ee16cfe](https://github.com/mderdzinski/smokescreen/commit/ee16cfefbe0ae919070c59adf630eee8da2df9f7))

## [0.25.4](https://github.com/mderdzinski/smokescreen/compare/v0.25.3...v0.25.4) (2026-07-04)


### Bug Fixes

* parameterize deployer specific values for public repository release ([b8d33f0](https://github.com/mderdzinski/smokescreen/commit/b8d33f01b0b4370915574fe442087dcaf51f291c))

## [0.25.3](https://github.com/mderdzinski/smokescreen/compare/v0.25.2...v0.25.3) (2026-07-04)


### Bug Fixes

* exclude disabled broker records from Status views ([0f55cfd](https://github.com/mderdzinski/smokescreen/commit/0f55cfd357bfd0e4a96cad7619d32aafe2182712))

## [0.25.2](https://github.com/mderdzinski/smokescreen/compare/v0.25.1...v0.25.2) (2026-07-04)


### Bug Fixes

* guard runbook shell snippets (sm-5ns) ([de1a5bc](https://github.com/mderdzinski/smokescreen/commit/de1a5bc7ddc0c5fe952c43d95be921413db4bf8d))

## [0.25.1](https://github.com/mderdzinski/smokescreen/compare/v0.25.0...v0.25.1) (2026-07-04)


### Bug Fixes

* add deploy variable guardrails ([275f871](https://github.com/mderdzinski/smokescreen/commit/275f871b3d28736a539557f0ee465992ba7a68e7))

# [0.25.0](https://github.com/mderdzinski/smokescreen/compare/v0.24.1...v0.25.0) (2026-07-04)


### Features

* replace identity docs with verification profile and smart INFO_REQUEST handling ([1d750e7](https://github.com/mderdzinski/smokescreen/commit/1d750e737dce672b019abda77e32880270eb590d))

## [0.24.1](https://github.com/mderdzinski/smokescreen/compare/v0.24.0...v0.24.1) (2026-07-04)


### Bug Fixes

* disabled brokers are authoritatively excluded from outreach queue ([de7a332](https://github.com/mderdzinski/smokescreen/commit/de7a332946703bc10fbf8a5a36bf84d354540fe0))

# [0.24.0](https://github.com/mderdzinski/smokescreen/compare/v0.23.0...v0.24.0) (2026-07-04)


### Features

* complete broker replies and trusted sender removal ([4c9d4f1](https://github.com/mderdzinski/smokescreen/commit/4c9d4f1a07e55be61baff59e3a14c9a49f7de917))

# [0.23.0](https://github.com/mderdzinski/smokescreen/compare/v0.22.0...v0.23.0) (2026-07-03)


### Features

* **dev:** SMOKESCREEN_ALLOW_SELF_REPLY testing bypass for solo end-to-end validation ([e18bc1b](https://github.com/mderdzinski/smokescreen/commit/e18bc1bcb65376ef0dc4ba79baa9ab78ce102583))

# [0.22.0](https://github.com/mderdzinski/smokescreen/compare/v0.21.0...v0.22.0) (2026-07-03)


### Features

* import CA 2026 data broker registry and scale UI ([8456d22](https://github.com/mderdzinski/smokescreen/commit/8456d22903b88294087f4ffaa752ceed8e29e47a))

# [0.21.0](https://github.com/mderdzinski/smokescreen/compare/v0.20.1...v0.21.0) (2026-07-03)


### Features

* **dashboard:** per-broker reset action on Brokers page ([7d47f6d](https://github.com/mderdzinski/smokescreen/commit/7d47f6db40dbb677239ff300f482b59586805827))

## [0.20.1](https://github.com/mderdzinski/smokescreen/compare/v0.20.0...v0.20.1) (2026-07-03)


### Bug Fixes

* apply smokescreen label to outbound outreach threads ([db13949](https://github.com/mderdzinski/smokescreen/commit/db13949bef1f5f42bffa09c834498a53a05b0ca6))

# [0.20.0](https://github.com/mderdzinski/smokescreen/compare/v0.19.1...v0.20.0) (2026-07-03)


### Features

* synthetic test broker via env vars for end-to-end testing ([12124d1](https://github.com/mderdzinski/smokescreen/commit/12124d152727d737ce537c36ae3358b7a4e3e974))

## [0.19.1](https://github.com/mderdzinski/smokescreen/compare/v0.19.0...v0.19.1) (2026-07-03)


### Bug Fixes

* harden re-request cadence with aware UTC ([de27fe7](https://github.com/mderdzinski/smokescreen/commit/de27fe78e39e363f42f7dce616e152f791b8ca5d))

# [0.19.0](https://github.com/mderdzinski/smokescreen/compare/v0.18.1...v0.19.0) (2026-07-03)


### Features

* **dashboard:** searchable trusted senders and cleaner top toolbar ([f7a11f6](https://github.com/mderdzinski/smokescreen/commit/f7a11f6d9b7bc1366cd48905abf0b62dc85f3377))

## [0.18.1](https://github.com/mderdzinski/smokescreen/compare/v0.18.0...v0.18.1) (2026-07-03)


### Bug Fixes

* **infra:** manage Firestore composite indexes in Terraform ([67c35ee](https://github.com/mderdzinski/smokescreen/commit/67c35ee54f31af3bd65d22459f079b6c2c77abcf))

# [0.18.0](https://github.com/mderdzinski/smokescreen/compare/v0.17.0...v0.18.0) (2026-07-03)


### Features

* embed trusted senders in settings ([e33dde7](https://github.com/mderdzinski/smokescreen/commit/e33dde7bff9989c08e840435db651558cef7f433))

# [0.17.0](https://github.com/mderdzinski/smokescreen/compare/v0.16.0...v0.17.0) (2026-07-03)


### Features

* T3a identity-documents change ([37bef26](https://github.com/mderdzinski/smokescreen/commit/37bef269c4449189b982a52fe796c2af48fac808))

# [0.16.0](https://github.com/mderdzinski/smokescreen/compare/v0.15.0...v0.16.0) (2026-07-03)


### Features

* add settings AI provider picker ([93894a5](https://github.com/mderdzinski/smokescreen/commit/93894a550a7e998c2d914eb2659ec85c9e21c7a1))

# [0.15.0](https://github.com/mderdzinski/smokescreen/compare/v0.14.0...v0.15.0) (2026-07-03)


### Features

* replace setup nav with settings ([2836109](https://github.com/mderdzinski/smokescreen/commit/283610986632e205c3636ec53b947bbb7c9edfb6))

# [0.14.0](https://github.com/mderdzinski/smokescreen/compare/v0.13.0...v0.14.0) (2026-07-03)


### Features

* redesign settings shell ([466e1a3](https://github.com/mderdzinski/smokescreen/commit/466e1a3f99c2ce203e91328b80fc5125476ad586))

# [0.13.0](https://github.com/mderdzinski/smokescreen/compare/v0.12.0...v0.13.0) (2026-07-03)


### Features

* add broker outreach switches (sm-r4p.6) ([170ae06](https://github.com/mderdzinski/smokescreen/commit/170ae06b4e5d82b26edfe8ced408775b7dc24dd6))

# [0.12.0](https://github.com/mderdzinski/smokescreen/compare/v0.11.1...v0.12.0) (2026-07-03)


### Features

* wire brokers outreach throw overlay ([0833d09](https://github.com/mderdzinski/smokescreen/commit/0833d09497bf332a588d940c3618c6e214e58885))

## [0.11.1](https://github.com/mderdzinski/smokescreen/compare/v0.11.0...v0.11.1) (2026-07-03)


### Bug Fixes

* align global motion CSS ([e7d9276](https://github.com/mderdzinski/smokescreen/commit/e7d92762c8069fc98ee5c42b5455fca6f6c25107))

# [0.11.0](https://github.com/mderdzinski/smokescreen/compare/v0.10.0...v0.11.0) (2026-07-03)


### Features

* add shared switch primitive ([078ca65](https://github.com/mderdzinski/smokescreen/commit/078ca65fc58c8a7c795be99cb12795b8dc7aa968))

# [0.10.0](https://github.com/mderdzinski/smokescreen/compare/v0.9.0...v0.10.0) (2026-07-03)


### Features

* generalize broker states and add timeout escalation (sm-aa1) ([7c9b718](https://github.com/mderdzinski/smokescreen/commit/7c9b718c168782e10c1ecf73683c76b428fccf2c))

# [0.9.0](https://github.com/mderdzinski/smokescreen/compare/v0.8.0...v0.9.0) (2026-07-02)


### Features

* **dashboard:** surface deletion re-request cadence in settings (sm-274) ([01e20c7](https://github.com/mderdzinski/smokescreen/commit/01e20c7a650084c5439a84a793aacb2a580da9ab))

# [0.8.0](https://github.com/mderdzinski/smokescreen/compare/v0.7.0...v0.8.0) (2026-07-02)


### Features

* make onboarding UI env-aware and provider-aware (sm-ewk) ([611f752](https://github.com/mderdzinski/smokescreen/commit/611f75208914eed07b3db1c66aabdbfa51f78b4f))

# [0.7.0](https://github.com/mderdzinski/smokescreen/compare/v0.6.0...v0.7.0) (2026-07-02)


### Features

* **ci:** automate deployment via terraform apply after release (sm-7e5) ([db1d26d](https://github.com/mderdzinski/smokescreen/commit/db1d26df3c97b1ef6af6031ed2b7313a6f5b1c24))

# [0.6.0](https://github.com/mderdzinski/smokescreen/compare/v0.5.0...v0.6.0) (2026-07-02)


### Features

* gate outreach on persisted broker selections (sm-sjz) ([83ff791](https://github.com/mderdzinski/smokescreen/commit/83ff791aa078fdc7373d193ef1e17c826010bae7))

# [0.5.0](https://github.com/mderdzinski/smokescreen/compare/v0.4.1...v0.5.0) (2026-07-02)


### Features

* **dashboard:** display app version in top bar (sm-8i9) ([762ed8f](https://github.com/mderdzinski/smokescreen/commit/762ed8f1983e923165a1029e807169109913f832))

## [0.4.1](https://github.com/mderdzinski/smokescreen/compare/v0.4.0...v0.4.1) (2026-07-02)


### Bug Fixes

* **infra:** use v2 Cloud Run Jobs endpoint in scheduler URIs (sm-3u3) ([2a50fdd](https://github.com/mderdzinski/smokescreen/commit/2a50fdd492107a1efbf56b6af9f0368e165c64c0))

# [0.4.0](https://github.com/mderdzinski/smokescreen/compare/v0.3.0...v0.4.0) (2026-07-02)


### Features

* **dashboard:** add logout button with IAP session clear (sm-3df) ([07f1800](https://github.com/mderdzinski/smokescreen/commit/07f1800803182075c7e66727356df2269d5c7b81))

# [0.3.0](https://github.com/mderdzinski/smokescreen/compare/v0.2.0...v0.3.0) (2026-07-02)


### Features

* **infra:** make anthropic secret conditional on ai_provider ([be0e02a](https://github.com/mderdzinski/smokescreen/commit/be0e02ac2664fca52ed95441f54f9667ae2b7f54))

# [0.2.0](https://github.com/mderdzinski/smokescreen/compare/v0.1.3...v0.2.0) (2026-07-02)


### Features

* add Vertex AI Gemini classifier provider ([93b559a](https://github.com/mderdzinski/smokescreen/commit/93b559a6690e74c9b53cfb000368d29e9da9eaa7))

## [0.1.3](https://github.com/mderdzinski/smokescreen/compare/v0.1.2...v0.1.3) (2026-07-02)


### Bug Fixes

* align needs attention review queue ([1b81d94](https://github.com/mderdzinski/smokescreen/commit/1b81d942c7960bef856f757c3673e2265edfc5c5))

## [0.1.2](https://github.com/mderdzinski/smokescreen/compare/v0.1.1...v0.1.2) (2026-07-02)


### Bug Fixes

* align status screen with v2 spec ([12d1c33](https://github.com/mderdzinski/smokescreen/commit/12d1c3380b738f6d9f2049ed35e5010334bcf5cd))

## [0.1.1](https://github.com/mderdzinski/smokescreen/compare/v0.1.0...v0.1.1) (2026-07-02)


### Bug Fixes

* align throw overlay reduced motion ([f62edd0](https://github.com/mderdzinski/smokescreen/commit/f62edd0ae6928a534c46266cff644ab16a8b7f61))

# [0.1.0](https://github.com/mderdzinski/smokescreen/compare/v0.0.7...v0.1.0) (2026-07-02)


### Features

* wire brand glyph surfaces ([ad3200f](https://github.com/mderdzinski/smokescreen/commit/ad3200ff5902a353879346a42b3feba75e586141))

## [0.0.7](https://github.com/mderdzinski/smokescreen/compare/v0.0.6...v0.0.7) (2026-07-02)


### Bug Fixes

* tighten onboarding step flow ([6d12b1a](https://github.com/mderdzinski/smokescreen/commit/6d12b1a24648e3894048931ffc989bcd481fafc9))

## [0.0.6](https://github.com/mderdzinski/smokescreen/compare/v0.0.5...v0.0.6) (2026-07-02)


### Bug Fixes

* refine broker registry validation ([399047e](https://github.com/mderdzinski/smokescreen/commit/399047e80c36f3dd4d145ad974e3d8e6995dc728))

## [0.0.5](https://github.com/mderdzinski/smokescreen/compare/v0.0.4...v0.0.5) (2026-07-02)


### Bug Fixes

* align motion library with v2 spec ([d4a532c](https://github.com/mderdzinski/smokescreen/commit/d4a532c3c7c4583b943a79e040f558de48aa1d67))

## [0.0.4](https://github.com/mderdzinski/smokescreen/compare/v0.0.3...v0.0.4) (2026-07-02)


### Bug Fixes

* tighten app shell navigation ([09c2feb](https://github.com/mderdzinski/smokescreen/commit/09c2feb4ccb81759147cb6e349a280784f5bc011))

## [0.0.3](https://github.com/mderdzinski/smokescreen/compare/v0.0.2...v0.0.3) (2026-07-02)


### Bug Fixes

* align component primitives with v2 spec ([69b0b24](https://github.com/mderdzinski/smokescreen/commit/69b0b2453ee572bb59edc6cb3dd944e6878e0587))

## [0.0.2](https://github.com/mderdzinski/smokescreen/compare/v0.0.1...v0.0.2) (2026-07-02)


### Bug Fixes

* **ci:** keep semantic-release github plugin from requiring issue writes ([dee0390](https://github.com/mderdzinski/smokescreen/commit/dee0390f50ca99b7f3e80a472a92cd28073c4286))

## [0.0.1](https://github.com/mderdzinski/smokescreen/compare/v0.0.0...v0.0.1) (2026-07-02)


### Bug Fixes

* complete T1 token theme revisions ([c294a71](https://github.com/mderdzinski/smokescreen/commit/c294a716b8f1fee3c1fc133e54722eedbb86eb92))
