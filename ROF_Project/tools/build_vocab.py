"""Authoring aid: writes rof/kb/vocab.json (KB-9, KB-10, KB-3). The JSON is the source of truth afterwards."""
import json, pathlib
STATES = {"AL":"Alabama","AK":"Alaska","AZ":"Arizona","AR":"Arkansas","CA":"California","CO":"Colorado","CT":"Connecticut","DE":"Delaware","DC":"District of Columbia","FL":"Florida","GA":"Georgia","HI":"Hawaii","ID":"Idaho","IL":"Illinois","IN":"Indiana","IA":"Iowa","KS":"Kansas","KY":"Kentucky","LA":"Louisiana","ME":"Maine","MD":"Maryland","MA":"Massachusetts","MI":"Michigan","MN":"Minnesota","MS":"Mississippi","MO":"Missouri","MT":"Montana","NE":"Nebraska","NV":"Nevada","NH":"New Hampshire","NJ":"New Jersey","NM":"New Mexico","NY":"New York","NC":"North Carolina","ND":"North Dakota","OH":"Ohio","OK":"Oklahoma","OR":"Oregon","PA":"Pennsylvania","RI":"Rhode Island","SC":"South Carolina","SD":"South Dakota","TN":"Tennessee","TX":"Texas","UT":"Utah","VT":"Vermont","VA":"Virginia","WA":"Washington","WV":"West Virginia","WI":"Wisconsin","WY":"Wyoming"}
LINES = {
 "homeowners": {"label":"Homeowners multi-peril","annual_statement_line":"Homeowners Multiple Peril","rrg_eligible":False,
   "synonyms":["ho mp","homeowners","homeowners mp","homeowners multi-peril","homeowners multiple peril","ho","hmp","ho-mp","homeowner"]},
 "commercial_auto":{"label":"Commercial auto","annual_statement_line":"Commercial Auto Liability / Physical Damage","rrg_eligible":"liability_only",
   "synonyms":["comm auto","commercial auto","commercial automobile","comm. auto","ca","commercial auto liability","comm auto liab","commercial auto liab"],
   "combines":["commercial_auto_liability","commercial_auto_physical_damage"]},
 "workers_comp":{"label":"Workers' compensation","annual_statement_line":"Workers' Compensation","rrg_eligible":False,
   "synonyms":["wc","workers comp","workers' comp","workers compensation","workers' compensation","work comp","worker's comp","workers comp."]},
 "other_liability":{"label":"Other liability (occurrence)","annual_statement_line":"Other Liability - Occurrence","rrg_eligible":True,
   "synonyms":["other liability","other liab","other liability occurrence","gl","general liability","other liability - occurrence"]},
 "commercial_multi_peril":{"label":"Commercial multiple peril","annual_statement_line":"Commercial Multiple Peril","rrg_eligible":False,
   "synonyms":["cmp","commercial multi peril","commercial multiple peril","commercial multi-peril"]},
 "private_passenger_auto":{"label":"Private passenger auto","annual_statement_line":"Private Passenger Auto","rrg_eligible":False,
   "synonyms":["ppa","private passenger auto","personal auto","private passenger"]},
 "farmowners":{"label":"Farmowners multi-peril","annual_statement_line":"Farmowners Multiple Peril","rrg_eligible":False,"synonyms":["farmowners","farmowners mp","farm owners"]},
 "inland_marine":{"label":"Inland marine","annual_statement_line":"Inland Marine","rrg_eligible":False,"synonyms":["inland marine","im"]},
 "medical_professional_liability":{"label":"Medical professional liability","annual_statement_line":"Medical Professional Liability","rrg_eligible":True,"synonyms":["med mal","medical professional liability","mpl"]},
 "products_liability":{"label":"Products liability","annual_statement_line":"Products Liability","rrg_eligible":True,"synonyms":["products liability","products liab"]}
}
vocab = {
 "version": "1.0.0",
 "states": STATES,
 "state_aliases": {"washington dc":"DC","washington d.c.":"DC","d.c.":"DC"},
 "lines": LINES,
 "ambiguous_labels": {
   "cpp": {"candidates":["commercial_multi_peril","commercial_auto","other_liability"],
           "note":"CPP (Commercial Package Policy) bundles several commercial lines and does not map to exactly one annual-statement line."},
   "package": {"candidates":["commercial_multi_peril"],"note":"Generic 'package' label is ambiguous."},
   "casualty": {"candidates":["other_liability","commercial_auto","workers_comp"],"note":"Generic 'casualty' label is ambiguous."}
 },
 "license_status_map": {
   "active": "active", "active - renewal pending": "active_renewal_pending", "active-renewal pending": "active_renewal_pending",
   "renewal pending": "active_renewal_pending", "suspended": "suspended", "expired": "expired", "revoked": "revoked",
   "surrendered": "surrendered", "pending": "pending", "inactive": "inactive", "lapsed": "expired"
 },
 "license_states_counting_as_licensed": ["active", "active_renewal_pending"],
 "entity_type_map": {
   "mutual": "mutual", "mutual p&c": "mutual", "mutual insurance company": "mutual", "stock": "stock", "stock p&c": "stock",
   "reciprocal": "reciprocal", "reciprocal exchange": "reciprocal", "rrg": "rrg", "risk retention group": "rrg",
   "captive": "captive", "surplus lines": "surplus_lines", "non-insurer holding company": "holding_company",
   "holding company": "holding_company", "other": "other"
 },
 "monopolistic_wc_states": {
   "states": {"OH": "Ohio Const. art. II, s. 35; Ohio R.C. ch. 4123 (BWC state fund) [verify]",
              "ND": "N.D. Cent. Code ch. 65-04 (WSI state fund) [verify]",
              "WA": "Wash. Rev. Code Title 51 (L&I state fund) [verify]",
              "WY": "Wyo. Stat. s. 27-14-101 et seq. (state fund) [verify]"},
   "note": "Self-insured employers are excepted; private carriers generally may not write primary WC in these states."
 },
 "rrg_restrictions": {
   "citation": "Liability Risk Retention Act, 15 U.S.C. ss. 3901(a)(2), 3901(a)(4), 3902(a)(1) [verify]",
   "barred_lines": ["workers_comp", "homeowners", "private_passenger_auto", "farmowners", "commercial_multi_peril", "inland_marine"],
   "liability_only_lines": ["commercial_auto"],
   "note": "RRGs may write liability insurance only; workers' compensation, personal-lines and property coverages are outside the federal definition."
 }
}
pathlib.Path("rof/kb/vocab.json").write_text(json.dumps(vocab, indent=2, sort_keys=True) + "\n")

# KB-3 adoption dataset. EVERY record below is an UNVERIFIED developer claim (verified=false): the rules engine treats it as unknown until
# an SME sets verified=true with a source, effective_date and last_checked (see `rof kb verify-adoption`).
def rec(status): return {"status": status, "verified": False, "source": None, "effective_date": None, "last_checked": None, "claimed_by": "developer draft"}
ALL = list(STATES)
adoption = {"_doc": "State adoption of NAIC models. Unknown/absent/unverified = unknown (never assumed true or false).", "version": "0.1.0-draft", "datasets": {
  "MODEL_668": {"name": "NAIC Insurance Data Security Model Law (#668)", "records": {**{s: rec("adopted") for s in ["OH", "IN", "KY", "MI", "TN"]}, "NY": rec("own_rule")}, "own_rule_citation": {"NY": "23 NYCRR 500"}},
  "MODEL_505": {"name": "NAIC Risk Management and ORSA Model Act (#505)", "records": {s: rec("adopted") for s in ALL if s != "DC"}},
  "MODEL_305": {"name": "NAIC Corporate Governance Annual Disclosure Model Act (#305)", "records": {}},
  "MODEL_440_GCC": {"name": "NAIC Holding Company Act (#440) GCC amendments", "records": {}},
  "MCAS": {"name": "NAIC Market Conduct Annual Statement participation", "records": {}},
  "CLIMATE_SURVEY": {"name": "NAIC Climate Risk Disclosure Survey participation", "records": {}}}}
pathlib.Path("rof/kb/adoption.json").write_text(json.dumps(adoption, indent=2, sort_keys=True) + "\n")
