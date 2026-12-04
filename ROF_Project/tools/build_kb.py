"""WARNING: this script REGENERATES rof/kb/kb.json from scratch and would erase reviewer approvals.
Once SME review has started, edit/approve kb.json only through `python -m rof kb ...` and do not run this script again."""
"""Authoring aid for rof/kb/kb.json.  The JSON file is the source of truth (A3); edit either, then review (KB-6).
DRAFT content: dates/citations written from general knowledge and NOT yet verified by a named SME reviewer."""
import json, pathlib
KB_DATE = "2026-11-20"
VERIFIER = "DRAFT - unreviewed (SME sign-off pending, KB-6)"
E = []
def add(id, name, cat, kind, rule, due, owner, recipient, channel, citation, *, level="state", scopes=("lead",),
        out_cat=None, freq="Annual", size=None, state_scope="none", adoption=None, superseded=None, rollover=None,
        conf="medium", note=None, adoption_state_rule=None, line=None, trigger=None, deadline=None, desc=None):
    E.append(dict(id=id, name=name, kb_category=cat, output_category=out_cat or {
        "statutory_financial":"financial","supplements":"financial","governance_orsa":"financial","holding_company":"financial",
        "market_conduct":"market conduct","cyber_privacy":"cyber","aml_ofac":"federal","federal_tax":"tax","sec":"federal",
        "federal_programs":"federal","state_line_specific":"line-specific","state_tax":"tax"}[cat],
        kind=kind, rule=rule, due=due, frequency=freq, owner_role=owner, recipient=recipient, channel=channel, citation=citation,
        level=level, scopes=list(scopes), size_trigger=size, state_scope=state_scope, adoption=adoption,
        superseded_in_states=superseded or {}, rollover=bool(rollover), confidence=conf, verify_note=note,
        jurisdiction={"federal":"Federal","state":"State","naic_model":"NAIC model (state adoption varies)"}[level],
        effective_from=None, effective_to=None, drafted_on=KB_DATE, last_verified=None, verifier=VERIFIER, prep_class="Track only",
        review={"status": "draft", "reviewer": None, "reviewed_on": None, "evidence": None}, version=1,
        version_history=[{"version": 1, "date": KB_DATE, "change": "initial draft (developer-authored, not SME-reviewed)", "author": "developer"}],
        source={"citation": citation, "jurisdiction_level": level, "url": None}, rollover_policy=rollover,
        line=line, trigger=trigger, deadline=deadline, description=desc or name))
ALL = {"always": True}
ROLL_IRC = {"policy": "next_business_day", "calendar": "us_federal", "source": "IRC s. 7503"}
def fx(f, op="true", v=None): return {"fact": f, "op": op, "value": v}
FIXED = lambda *md: {"type": "fixed", "dates": [list(x) for x in md]}
NO_DATE = lambda text: {"type": "no_nominal_date", "text": text}
EVENT = {"type": "event"}
ONGOING = {"type": "ongoing"}
ORSA_DEF = "Annual direct written plus assumed premium (profile holds DWP only; unaffiliated assumed premium not captured - verify)"
SIZE = lambda lvl, t: {"level": lvl, "threshold_usd": t, "comparator": "gte", "basis_year_rule": "latest_filed_fy", "premium_definition": ORSA_DEF, "requires_assumed_premium": True}
NAIC = "NAIC electronic filing (annual statement filing system)"
# ---- Statutory financial reporting
add("FIN-AS","Annual Statement (P&C blank)","statutory_financial","recurring",ALL,FIXED((3,1)),"Controller","Domiciliary state regulator and NAIC (copy to each licensed state)",NAIC,
    "NAIC Annual Statement Instructions - Property/Casualty; state insurance codes (state cites: verify)",scopes=("lead","rrg"),conf="high",state_scope="domicile")
add("FIN-QS","Quarterly Statements (Q1-Q3)","statutory_financial","recurring",ALL,FIXED((5,15),(8,15),(11,15)),"Controller","Domiciliary state regulator and NAIC",NAIC,
    "NAIC Quarterly Statement Instructions - Property/Casualty",scopes=("lead","rrg"),freq="Quarterly",conf="high",state_scope="domicile",
    note="Weekend/holiday rollover is not stated in the KB; confirm with the domiciliary regulator.")
add("FIN-AFR","Annual Audited Financial Report (CPA audit)","statutory_financial","recurring",ALL,FIXED((6,1)),"Controller","Domiciliary state regulator",NAIC,
    "NAIC Annual Financial Reporting Model Regulation (#205), s. 4 (Model Audit Rule)",level="naic_model",scopes=("lead","rrg"),conf="high",state_scope="domicile")
add("FIN-ICFR","Management's Report of Internal Control over Financial Reporting","statutory_financial","recurring",{"size":True},FIXED((6,1)),"Controller","Domiciliary state regulator",NAIC,
    "NAIC Annual Financial Reporting Model Regulation (#205), s. 16 (premium >= $500M)",level="naic_model",size=SIZE("entity",500_000_000),conf="medium",state_scope="domicile",
    note="Threshold and due date per model; confirm domiciliary state adoption.")
add("FIN-MDA","Management's Discussion and Analysis","statutory_financial","recurring",ALL,FIXED((3,1)),"Controller","Domiciliary state regulator and NAIC",NAIC,
    "NAIC Annual Statement Instructions - Management's Discussion and Analysis",scopes=("lead","rrg"),conf="medium",state_scope="domicile")
add("SUP-RBC","Risk-Based Capital (RBC) Report","supplements",  "recurring",ALL,FIXED((3,1)),"Controller","Domiciliary state regulator and NAIC",NAIC,
    "NAIC Risk-Based Capital for Insurers Model Act (#312); P&C RBC Report Including Overview and Instructions",level="naic_model",scopes=("lead","rrg"),conf="high",state_scope="domicile")
add("SUP-SAO","Statement of Actuarial Opinion","supplements","recurring",ALL,FIXED((3,1)),"Chief Actuary","Domiciliary state regulator and NAIC",NAIC,
    "NAIC Annual Statement Instructions - Statement of Actuarial Opinion",scopes=("lead","rrg"),conf="high",state_scope="domicile")
add("SUP-AOS","Actuarial Opinion Summary (AOS)","supplements","recurring",ALL,FIXED((3,15)),"Chief Actuary","Domiciliary commissioner (confidential)","State-specific / NAIC filing channel (verify)",
    "NAIC Annual Statement Instructions - Actuarial Opinion Summary",conf="medium",state_scope="domicile",
    note="Some states exempt small insurers or set a different date - verify.")
add("SUP-IEE","Insurance Expense Exhibit (IEE)","supplements","recurring",ALL,FIXED((4,1)),"Controller","Domiciliary state regulator and NAIC",NAIC,
    "NAIC Annual Statement Instructions - Insurance Expense Exhibit",conf="medium",state_scope="domicile")
add("SUP-SIRI","Supplemental Investment Risks Interrogatories","supplements","recurring",ALL,FIXED((3,1)),"Controller","Domiciliary state regulator and NAIC",NAIC,
    "NAIC Annual Statement Instructions - Supplemental Investment Risks Interrogatories",conf="medium",state_scope="domicile")
add("FIN-RRG-COPY","RRG: copy of annual statement and actuarial opinion to each state where registered","statutory_financial","recurring",
    fx("entity_type","in",["rrg"]),FIXED((3,1)),"RRG Manager","Insurance commissioner of each registered state","State portal / mail (verify per state)",
    "Liability Risk Retention Act, 15 U.S.C. s. 3902(d) [verify]; state RRG registration statutes",level="federal",scopes=("rrg",),conf="medium",state_scope="registered")
add("TAX-RRG-PREM","RRG: state premium tax returns in registered states","state_tax","recurring",
    fx("entity_type","in",["rrg"]),NO_DATE("Varies by state (commonly Mar 1 annual with quarterly estimates) - verify per state"),"RRG Manager","State departments of insurance / revenue","State portal (verify)",
    "State premium tax statutes; Liability Risk Retention Act, 15 U.S.C. s. 3902(a)(1) [verify]",scopes=("rrg",),freq="Annual / quarterly (varies)",conf="verify",state_scope="registered")
# ---- Governance / ORSA / CGAD
for lvl, t, who in (("entity",500_000_000,"entity"),("group",1_000_000_000,"group")):
    sc = ("lead",) if lvl=="entity" else ("group",)
    add(f"GOV-ORSA-{"ENT" if lvl=="entity" else "GRP"}",f"ORSA Summary Report ({who}-level trigger)","governance_orsa","recurring",{"size":True},
        NO_DATE("Annual; date set by the lead state / domiciliary commissioner (not fixed in the model)"),"Chief Risk Officer","Lead-state commissioner","State-specified (NAIC ORSA guidance manual)",
        f"NAIC Risk Management and Own Risk and Solvency Assessment Model Act (#505): {'$500M individual insurer' if lvl=='entity' else '$1B group'} premium threshold",
        level="naic_model",scopes=sc,size=SIZE(lvl,t),adoption="MODEL_505",state_scope="domicile",conf="medium",
        note="ORSA filing date is lead-state specific; confirm date with the lead state.")
    add(f"GOV-CGAD-{"ENT" if lvl=="entity" else "GRP"}",f"Corporate Governance Annual Disclosure (CGAD) ({who}-level trigger)","governance_orsa","recurring",{"size":True},
        FIXED((6,1)),"Corporate Secretary / Legal","Domiciliary commissioner","State-specified",
        f"NAIC Corporate Governance Annual Disclosure Model Act (#305) and Regulation (#306): {'$500M individual insurer' if lvl=='entity' else '$1B group'} premium threshold",
        level="naic_model",scopes=sc,size=SIZE(lvl,t),adoption="MODEL_305",state_scope="domicile",conf="verify",
        note="Due date and state adoption vary (model default June 1) - verify.")
add("GOV-GCC","Group Capital Calculation (GCC)","governance_orsa","recurring",{"all":[fx("group_member"),{"size":True}]},NO_DATE("Annual, filed by the ultimate controlling person; date per lead state (commonly with the Form B cycle) - verify"),
    "Chief Risk Officer","Lead-state commissioner","NAIC GCC template / state-specified",
    "NAIC Insurance Holding Company System Model Act (#440), s. 4 (GCC amendments); exemption for groups under $1B premium",level="naic_model",scopes=("group",),
    size=SIZE("group",1_000_000_000),adoption="MODEL_440_GCC",state_scope="domicile",conf="verify",
    note="Exemption conditions beyond the premium threshold (e.g., US-only operations) need Legal review.")
# ---- Holding company
HC = fx("group_member")
add("HC-FORMB","Form B Insurance Holding Company System Annual Registration Statement","holding_company","recurring",HC,{"type":"days_after_fye","days":120},"Corporate Secretary / Legal","Domiciliary commissioner (and NAIC IRIS/OFS where required)","State-specified / NAIC filing system",
    "NAIC Insurance Holding Company System Model Act (#440), s. 4; Model Regulation (#450)",level="naic_model",conf="verify",state_scope="domicile",rollover=None,
    note="Model: 120 days after FYE; some states differ (legacy sources disagreed). Confirm with the domiciliary regulator.")
add("HC-FORMF","Form F Enterprise Risk Report","holding_company","recurring",HC,{"type":"days_after_fye","days":120},"Corporate Secretary / Legal","Lead-state commissioner","State-specified",
    "NAIC Insurance Holding Company System Model Act (#440), s. 4(L); Form F",level="naic_model",scopes=("ucp",),conf="verify",state_scope="domicile",
    note="Filed by the ultimate controlling person; timing varies by lead state - verify.")
add("HC-AMEND","Form B amendment for material changes","holding_company","event",HC,EVENT,"Corporate Secretary / Legal","Domiciliary commissioner","State-specified",
    "NAIC Insurance Holding Company System Model Act (#440), s. 4(C) [verify]",level="naic_model",trigger="Material change to the registration statement (e.g., change in controlling person, officers)",deadline="Within 15 days after the end of the month in which the change occurs (model default; verify)",conf="verify",state_scope="domicile")
add("HC-FORMD","Form D prior notice of affiliate transactions","holding_company","event",HC,EVENT,"Corporate Secretary / Legal","Domiciliary commissioner","State-specified",
    "NAIC Insurance Holding Company System Model Act (#440), s. 5; Form D",level="naic_model",trigger="Material transaction with an affiliate (e.g., management agreement, cost-sharing, reinsurance, loans above thresholds)",deadline="Notice at least 30 days before the transaction (unless disapproved)",conf="medium",state_scope="domicile")
add("HC-FORMA","Form A prior approval of acquisition of control","holding_company","event",HC,EVENT,"Corporate Secretary / Legal","Domiciliary commissioner","State-specified",
    "NAIC Insurance Holding Company System Model Act (#440), s. 3; Form A",level="naic_model",trigger="Proposed acquisition or change of control of the domestic insurer",deadline="Prior approval required before closing",conf="medium",state_scope="domicile")
# ---- Market conduct
for ln, nm in (("homeowners","Homeowners"),("commercial_auto","Commercial Auto"),("workers_comp","Workers' Compensation")):
    add(f"MC-MCAS-{ {"homeowners":"HO","commercial_auto":"CA","workers_comp":"WC"}[ln] }",f"Market Conduct Annual Statement - {nm}","market_conduct","recurring",fx("has_line","eq",ln),FIXED((4,30)),"Compliance","State insurance departments participating in MCAS","NAIC MCAS electronic filing",
        "NAIC Market Conduct Annual Statement blanks and state bulletins; NAIC Market Regulation Handbook",level="naic_model",size={"level":"state_line","line":ln,"threshold_usd":50_000,"comparator":"gte","basis_year_rule":"latest_filed_fy","premium_definition":"State direct written premium in the MCAS line (state thresholds vary; $50,000 is the commonly used default - verify)"},
        state_scope="licensed",adoption="MCAS",freq="Annual",conf="verify",line=ln,
        note="MCAS participation, lines and thresholds are state-specific; confirm each state's bulletin. Date shown is a typical NAIC deadline.")
add("MC-DATACALL","State market conduct data call (ad hoc)","market_conduct","event",{"open_item":"market_conduct_data_call"},EVENT,"Compliance","Requesting state insurance department","Per data call instructions",
    "State market conduct statutes and examination authority (state specific)",trigger="Receipt of a state market conduct data call or exam letter",deadline="As stated in the request (state-specific)",conf="verify",state_scope="licensed",
    note="Applicability depends on an unresolved open item (which state issued the data call).")
# ---- Cyber / privacy
add("CY-NYDFS-CERT","NYDFS Cybersecurity annual certification (Part 500)","cyber_privacy","recurring",fx("licensed_in","in",["NY"]),FIXED((4,15)),"CISO","NY Department of Financial Services","NYDFS Portal",
    "23 NYCRR 500.17(b)",conf="high",state_scope="states:NY",rollover=None)
add("CY-NYDFS-72H","NYDFS cybersecurity event notice (72 hours)","cyber_privacy","event",fx("licensed_in","in",["NY"]),EVENT,"CISO","NY Department of Financial Services","NYDFS Portal",
    "23 NYCRR 500.17(a)",trigger="Cybersecurity event meeting Part 500 notice criteria",deadline="As promptly as possible, within 72 hours of determination",conf="high",state_scope="states:NY")
add("CY-NYDFS-RANSOM","NYDFS extortion payment notice and 30-day explanation","cyber_privacy","event",fx("licensed_in","in",["NY"]),EVENT,"CISO","NY Department of Financial Services","NYDFS Portal",
    "23 NYCRR 500.17(c)",trigger="Extortion payment made in connection with a cybersecurity event",deadline="Notice within 24 hours; written explanation within 30 days",conf="medium",state_scope="states:NY")
add("CY-668-CERT","Insurance Data Security annual certification to commissioner","cyber_privacy","recurring",ALL,FIXED((2,15)),"CISO","Domiciliary commissioner","State-specified (verify)",
    "NAIC Insurance Data Security Model Law (#668), s. 4(I); Ohio R.C. ch. 3965 (verify section)",level="naic_model",adoption="MODEL_668",state_scope="domicile",conf="verify",
    note="Applies only where the domiciliary state adopted #668; date varies (Feb 15 in many adopting states).")
add("CY-668-EVENT","Cybersecurity event notice to commissioner (Model #668 states)","cyber_privacy","event",ALL,EVENT,"CISO","Commissioner of domiciliary and affected states","State-specified",
    "NAIC Insurance Data Security Model Law (#668), s. 6",level="naic_model",adoption="MODEL_668",state_scope="licensed",superseded={"NY":"CY-NYDFS-72H"},
    trigger="Cybersecurity event meeting the state notification criteria",deadline="Model: within 72 hours (some states differ, e.g., 3 business days) - verify per state",conf="verify")
add("CY-BREACH","State consumer data-breach notification","cyber_privacy","event",ALL,EVENT,"Chief Privacy Officer / Legal","Affected consumers and state attorneys general / regulators","Per state statute",
    "State data breach notification statutes (all states; deadlines and thresholds vary)",trigger="Unauthorized acquisition of personal information of residents",deadline="State-specific (commonly 30-60 days; verify per state)",conf="verify",state_scope="licensed")
add("CY-PRIVACY","Consumer privacy notices (GLBA / NAIC privacy model)","cyber_privacy","ongoing",ALL,ONGOING,"Compliance","Consumers (initial and annual notice); opt-out handling","Mail / electronic delivery",
    "Gramm-Leach-Bliley Act, 15 U.S.C. s. 6801 et seq.; NAIC Privacy of Consumer Financial and Health Information Regulation (#672)",level="federal",freq="At relationship start and annually unless the exception applies",conf="verify")
# ---- SEC
PUB = fx("public_company")
add("SEC-10K","SEC Form 10-K annual report","sec","recurring",PUB,NO_DATE("60/75/90 days after fiscal year end depending on filer status (e.g., Mar 1 / Mar 16 / Mar 31 for calendar-year filers) - verify filer status"),"Corporate Secretary / Legal","U.S. SEC","EDGAR",
    "Securities Exchange Act of 1934 s. 13(a); 17 CFR 249.310; Regulation S-K (incl. Item 106 cybersecurity)",level="federal",conf="high")
add("SEC-10Q","SEC Form 10-Q quarterly reports","sec","recurring",PUB,NO_DATE("40/45 days after quarter end depending on filer status"),"Controller","U.S. SEC","EDGAR",
    "Securities Exchange Act of 1934 s. 13(a); 17 CFR 249.308a",level="federal",freq="Quarterly",conf="high")
add("SEC-8K-CYBER","SEC Form 8-K Item 1.05 material cybersecurity incident disclosure","sec","event",PUB,EVENT,"Corporate Secretary / Legal","U.S. SEC","EDGAR",
    "17 CFR 249.308 (Form 8-K, Item 1.05)",level="federal",trigger="Determination that a cybersecurity incident is material",deadline="Within 4 business days after the materiality determination",conf="high")
add("SEC-8K","SEC Form 8-K current reports (other items)","sec","event",PUB,EVENT,"Corporate Secretary / Legal","U.S. SEC","EDGAR",
    "17 CFR 249.308 (Form 8-K)",level="federal",trigger="Specified material events (e.g., agreements, officer changes, results)",deadline="Generally within 4 business days of the event",conf="high")
add("SEC-VP","Registered / variable product filings (SEC and FINRA)","sec","ongoing",fx("writes_variable_products"),ONGOING,"Corporate Secretary / Legal","U.S. SEC and FINRA","EDGAR / FINRA systems",
    "Securities Act of 1933; Investment Company Act of 1940; FINRA rules (verify applicable forms)",level="federal",freq="Varies by product",conf="verify")
# ---- AML / OFAC
AML = fx("writes_aml_products")
add("AML-PROGRAM","AML program for covered insurance products","aml_ofac","ongoing",AML,ONGOING,"Compliance","FinCEN (examined by IRS/regulators)","Internal program; no filing",
    "31 CFR 1025.210 (insurance company AML program)",level="federal",freq="Ongoing; independent testing periodically",conf="medium")
add("AML-SAR","Suspicious Activity Report (SAR)","aml_ofac","event",AML,EVENT,"Compliance","FinCEN","BSA E-Filing",
    "31 CFR 1025.320",level="federal",trigger="Detection of a reportable suspicious transaction involving covered products",deadline="Within 30 calendar days of initial detection (60 if no suspect identified)",conf="high")
add("OFAC-BLOCK","OFAC blocked-property report","aml_ofac","event",ALL,EVENT,"Compliance","OFAC (U.S. Treasury)","OFAC Reporting System",
    "31 CFR 501.603",level="federal",trigger="Property blocked under OFAC sanctions programs",deadline="Within 10 business days of blocking",conf="high")
add("OFAC-ANNUAL","OFAC annual report of blocked property","aml_ofac","recurring",{"review":"Applies only if blocked property is held as of June 30; the profile does not record this"},FIXED((9,30)),"Compliance","OFAC (U.S. Treasury)","OFAC Reporting System",
    "31 CFR 501.603(b)(2)",level="federal",conf="medium",note="Applies only if blocked property is held as of June 30; profile does not record this - confirm.")
add("OFAC-REJECT","OFAC rejected-transaction report","aml_ofac","event",ALL,EVENT,"Compliance","OFAC (U.S. Treasury)","OFAC Reporting System",
    "31 CFR 501.604",level="federal",trigger="Transaction rejected because of an OFAC sanctions prohibition",deadline="Within 10 business days of the rejection",conf="high")
# ---- Federal tax
add("TAX-1120PC","Federal income tax return - Form 1120-PC","federal_tax","recurring",fx("entity_type","in",["stock","mutual","reciprocal","other"]),FIXED((4,15)),"Tax","IRS","IRS e-file (MeF)",
    "IRC ss. 831, 6072(a); Form 1120-PC instructions",level="federal",scopes=("lead",),conf="high",rollover=ROLL_IRC,
    note="Calendar-year taxpayer; extension (Form 7004) shifts the filing date, not the payment date.")
add("TAX-EST","Federal estimated tax installments (Form 1120-W)","federal_tax","recurring",fx("entity_type","in",["stock","mutual","reciprocal","other"]),FIXED((4,15),(6,15),(9,15),(12,15)),"Tax","IRS","EFTPS",
    "IRC s. 6655",level="federal",freq="Quarterly",conf="high",rollover=ROLL_IRC)
add("TAX-INFO","Information returns (Forms 1099 / W-2)","federal_tax","recurring",ALL,FIXED((1,31)),"Tax","IRS and recipients","IRS FIRE/IRIS",
    "IRC ss. 6041, 6051, 6071; 1099-NEC / W-2 deadlines (other 1099 types differ)",level="federal",conf="medium",rollover=ROLL_IRC)
add("TAX-PREM","State premium tax returns and prepayments","state_tax","recurring",ALL,NO_DATE("Varies by state (commonly Mar 1 annual return with quarterly estimates) - verify per state"),"Tax","State departments of insurance / revenue","State portals",
    "State premium tax statutes (state-specific; verify)",state_scope="licensed",freq="Annual / quarterly (varies)",conf="verify")
# ---- Federal programs
add("FED-WYO","NFIP Write-Your-Own: financial and transaction reporting","federal_programs","ongoing",fx("participates_wyo"),ONGOING,"Claims Operations","FEMA / NFIP Bureau","NFIP bureau / WYO systems",
    "44 CFR Part 62, App. A (WYO Arrangement); NFIP Transaction Record Reporting and Processing (TRRP) Plan",level="federal",freq="Monthly (deadlines per TRRP Plan - verify)",conf="verify")
add("FED-S111","Medicare Section 111 mandatory reporting (RRE)","federal_programs","recurring",fx("participates_section111"),NO_DATE("Quarterly file submission in the window assigned to the RRE - verify with the CMS COBSW schedule"),"Claims Operations","CMS Benefits Coordination & Recovery Center","Section 111 COBSW",
    "42 U.S.C. s. 1395y(b)(8); CMS Section 111 NGHP User Guide",level="federal",freq="Quarterly",conf="medium")
add("FED-CROP","Federal crop insurance reporting (FCIC SRA)","federal_programs","ongoing",fx("participates_crop"),ONGOING,"Claims Operations","USDA Risk Management Agency","RMA systems",
    "7 CFR Part 400; Standard Reinsurance Agreement",level="federal",freq="Per SRA schedule",conf="verify")
add("FED-TRIA","Terrorism Risk Insurance Act data call / policyholder disclosures","federal_programs","ongoing",{"any":[fx("has_line","eq","commercial_auto"),fx("has_line","eq","workers_comp"),fx("has_line","eq","commercial_multi_peril")]},ONGOING,"Compliance","U.S. Treasury (Federal Insurance Office)","Treasury data call portal",
    "Terrorism Risk Insurance Act of 2002, as amended; 31 CFR Part 50",level="federal",freq="Annual data call (date set by Treasury each year) and policy disclosures",conf="verify")
add("FED-CLIMATE","NAIC Climate Risk Disclosure Survey","federal_programs","recurring",{"size":True},FIXED((8,31)),"Chief Risk Officer","Participating state insurance departments via NAIC","NAIC survey platform",
    "NAIC Climate Risk Disclosure Survey (participating states); threshold: $100M national premium",level="naic_model",size={"level":"entity","threshold_usd":100_000_000,"comparator":"gte","basis_year_rule":"latest_filed_fy","premium_definition":"Prior-year national direct written premium (verify definition)"},
    adoption="CLIMATE_SURVEY",state_scope="licensed",conf="verify",out_cat="financial",
    note="Participating states, threshold and date must be confirmed against the current NAIC survey notice.")
# ---- State line-specific
add("LS-RATEFORM","Rate and form filings (SERFF)","state_line_specific","ongoing",ALL,ONGOING,"Product / Filings","State insurance departments","SERFF",
    "State rate and form filing statutes by line (prior-approval / file-and-use varies by state and line)",state_scope="licensed",freq="Before use / on change",conf="verify")
add("LS-FROI","Workers' compensation First Report of Injury","state_line_specific","event",fx("has_line","eq","workers_comp"),EVENT,"Claims Operations","State workers' compensation agencies","IAIABC EDI / state portal",
    "State workers' compensation statutes and regulations (deadlines vary)",trigger="Notice or knowledge of a work-related injury claim",deadline="State-specific (commonly 7-14 days; verify per state)",state_scope="licensed_with_line:workers_comp",conf="verify",line="workers_comp")
add("LS-WC-STAT","Workers' compensation unit statistical reports","state_line_specific","ongoing",fx("has_line","eq","workers_comp"),ONGOING,"Chief Actuary","State rating bureaus (NCCI or independent bureau)","Bureau EDI",
    "NCCI Statistical Plan; independent bureau plans (e.g., state-specific) - verify bureau by state",state_scope="licensed_with_line:workers_comp",freq="Per policy: 18-, 30-, 42-month reports (verify)",conf="verify",line="workers_comp")
pathlib.Path("rof/kb/kb.json").write_text(json.dumps({
    "kb_version": "0.2.0-draft", "kb_date": KB_DATE, "status": "DRAFT - not approved by a named reviewer (KB-6)", "release_approved_by": None,
    "stale_after_days": 365, "history": [{"version": "0.2.0-draft", "date": KB_DATE, "change": "effective/verified dates cleared (were placeholders); review workflow added; adoption moved to adoption.json"}], "entries": E}, indent=2, sort_keys=True) + "\n")
print(len(E), "entries")
