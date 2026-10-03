"""Compile every handler the app RENDERS, not the ones in its source.

`node --check` on the <script> block never sees an on*= attribute: the HTML parser
decodes character references first, then compiles the attribute as its own script. A
"\n" written into an attribute becomes a real newline inside a JS string literal, which
is a syntax error the browser reports as `(index):1:NN` — invisible to every other check
here. That is exactly how the step-2 Download button shipped broken.
"""
import json, pathlib, re, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent.parent
SHIM = """
global.document={querySelector:()=>({value:"",innerHTML:"",className:""}),createElement:()=>({click(){},style:{}}),addEventListener(){}};
global.fetch=async()=>({status:200,json:async()=>({})});
global.crypto={randomUUID:()=>"51c5e672-83da-41ed-b63f-c9f8713d0029"};
global.navigator={};global.location={};global.URL={createObjectURL:()=>"",revokeObjectURL(){}};
global.Blob=function(){};global.setTimeout=()=>0;
"""
# Values chosen to be hostile: quotes and apostrophes in anything user-controlled.
STATE = """
Object.assign(S, {
  tab:"onboard", base:"https://api.x", key:"k", tenant:"t", tenantName:"O'Brien \\"Demo\\"",
  tenantId:"NJ5", acct:"027053844615", ext:"51c5e672-83da-41ed-b63f-c9f8713d0029",
  acctVia:"default", acctErr:"", acctSample:"", integration:"default.cloudtrail.1_0_6",
  scenario:"s3-existing", famExtra:{dataformat:"json"},
  opts:{region:"us-east-1", bucket:"acme-security-logs", prefix:"AWSLogs/"},
  scope:"all", roleMode:"existing", existingRole:"Corp'Role\\"X", bucketMode:"existing",
  gen:{all:[{name:"a.yaml",content:"x"}], cli:[{name:"b.sh",content:"y"}]}, warn:"w",
  fields:{role_arn:"arn:aws:iam::1:role/r", region:"us-east-1"}, parseNotes:["n"],
  parsed:true, created:null, configs:[{id:"c-1",name:"O'Brien \\"cfg\\""}], diag:null,
  lastError:"", lastPayload:null, showPayload:true,
});
BOOT = {bases:{prod:"https://p",dev1:"https://d"}, catalog:[
  {integrationId:"default.cloudtrail.1_0_6", label:"CloudTrail's \\"logs\\"", family:"s3_sqs_role", extraParams:{}}],
  familyRequired:{s3_sqs_role:["region","role_arn","external_id","s3_bucket","sqs_url","sqs_queue_arn"]},
  familyParams:{s3_sqs_role:{from_record:["s3_bucket","sqs_url","sqs_queue_arn"],defaults:{},asks:{}}},
  formats:["cfn","cli"]};
const out = [connectBody(), valuesBody(), sourceBody(), configBody(), planBody(),
             recordBody(), createBody(), diagnoseView()].join("\\n");
console.log(JSON.stringify(out));
"""


def main():
    page = HERE / "static/index-light.html"
    js = page.read_text(encoding="utf-8").split("<script>", 1)[1] \
             .rsplit("</script>", 1)[0].replace("__LAUNCHPAD_TOKEN__", "T")
    r = subprocess.run(["node", "-e", SHIM + js + STATE],
                       capture_output=True, text=True, timeout=90)
    if r.returncode:
        print("  ✗ the light page could not render:",
              (r.stderr.strip().splitlines() or ["?"])[-1][:160])
        return 1
    html = json.loads(r.stdout.strip())
    handlers = re.findall(r'on(?:click|change|input)="([^"]*)"', html)
    broken = []
    for h in handlers:
        dec = (h.replace("&quot;", '"').replace("&#39;", "'").replace("&amp;", "&")
                 .replace("&lt;", "<").replace("&gt;", ">"))
        c = subprocess.run(["node", "--check", "-"],
                           input="(function(){" + dec + "})",
                           capture_output=True, text=True)
        if c.returncode:
            broken.append(dec[:110])
    print(f"  {'✓' if not broken else '✗'} {len(handlers)} rendered handlers compile"
          + ("" if not broken else f", {len(broken)} BROKEN"))
    for b in broken[:6]:
        print("      →", b.replace("\n", "\\n"))
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
