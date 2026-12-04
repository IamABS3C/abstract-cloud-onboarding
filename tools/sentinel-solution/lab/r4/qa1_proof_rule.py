import json,sys
P="security.abs.rules.avro.state."
def s(path,val):
    return {"field":{"field_path":path,"field_type":"STRING"},"order":0,"comparison":{P+"Compare_String_String":{"target":{"string":val},"operator":"EQUALS","case_sensitive":True}}}
def rule(name, extra=None):
    conds=[s("data_stream.dataset","wasm-qa-functions"),s("vendor","AWS"),s("type","event")]
    if extra: conds.append(extra)
    for i,c in enumerate(conds): c["order"]=i
    return {"name":name,"description":"Round 4 Tune at Source suppression proof (temporary; deleted after the proof).","type":"conditional","action":"realtime",
     "severity":"low","state":"development","tags":[],
     "query_json":{"actions":[{"type":"CREATE_FINDING","config":{P+"CreateFindingConfig":{}},"triggers":[{P+"OnEveryEventTrigger":{}}],"is_action_enabled":True}],
      "ruleType":"normal","stats_monitor":{"null":None},
      "condition_combination":{P+"ConditionCombination":{"order":0,"operator":"ALL","conditions":conds,"combinations":[],"jqConditions":[],"modelConditions":[],"orderedConditions":[]}},
      "aggregation_combination":{"null":None}}}
ipc={"field":{"field_path":"source_ipv4","field_type":"IPV4"},"order":3,"comparison":{P+"Compare_IPv4_IPv4":{"target":{"string":"96.246.140.131"},"operator":"DOES_NOT_EQUAL"}}}
json.dump(rule("r4-validate-control"),open("v-control.json","w"))
json.dump(rule("r4-validate-ip",ipc),open("v-ip.json","w"))
bad=json.loads(json.dumps(ipc)); bad["comparison"]={P+"Compare_IPv4_IPv4":{"target":{"string":"96.246.140.131"},"operator":"NOT_A_REAL_OP"}}
json.dump(rule("r4-validate-neg",bad),open("v-neg.json","w"))
json.dump(rule(sys.argv[1] if len(sys.argv)>1 else "r4-tune-proof"),open("rule-create.json","w"))
