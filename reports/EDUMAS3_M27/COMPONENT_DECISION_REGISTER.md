# Component decision register (M27)

M27 changes only; everything else is as in `../EDUMAS3_M26F/COMPONENT_DECISION_REGISTER.md`.

| Component | Decision | Default | Basis |
|---|---|---|---|
| Typed learner record, controller, hybrid extraction, version check at publication | keep | on | M26 |
| Answer guard | keep, **known weak** | on | C: give-aways common in all arms |
| Textbook library and search (k1) | available | off | A, C |
| Prerequisite expansion (k2) | rejected | off | A |
| Deterministic claim checks | available | off | B |
| Model-based claim check | rejected | off | B |
| Question-first fix | available | off | C |
| Course compiler, linear algebra course | experimental | not loaded | onboarding report |
| Stored state projection | not adopted | | scalability report |
| App: course provenance, memory caption | ship | on | browser run |
| App: sources and check results | ship | appear only when the features are on | browser run |
| Give-away check label | reworded | | browser run: a give-away passed under the old label |
