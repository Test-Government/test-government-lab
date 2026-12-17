#!/usr/bin/env python3
"""Smoke test of the lab deployment on the stack's kind cluster, from the jail.

It reads the cluster with kubectl (pods, Services, the mock's environment) and asks the mock
and the PKI over HTTP through the kind node's node ports, with Python's own HTTP client: no
curl, wget or openssl runs in the jail. The mock is asked what its own scripts/e2e.sh asks,
with the mock's own accounts (its README, "Accounts and outcomes"):

  always         all Deployments rolled out; the pods are sound (one each, ready, not root,
                 read-only root); /health; /mid-api/version equals the mock's
                 demo-version.txt; certificate of account 05 is NOT_FOUND; signature and
                 authentication of account 07 end USER_CANCELLED; the PKI's management API
                 and trust bundle answer; the Smart-ID mock (SID-mock, API v2) lists its
                 accounts, completes a certificate choice of one of its OK accounts with a
                 certificate of the lab PKI, and ends an authentication of a refusing
                 account USER_REFUSED; the Smart-ID v3 mock (smart-id-mock) is given the lab
                 PKI's management API, answers /health and its OpenAPI document, lists its
                 accounts, ends a notification authentication of a refusing account
                 USER_REFUSED and answers 404 for a session it does not have;
                 the trust list server (TSL-test-server) serves a signed
                 list of lists that points at its own signed trusted list, and one file byte
                 for byte as the checkout has it; every component serves its metrics in
                 the Prometheus text format under the names the five share (the request
                 histogram, CPU and memory of the process, and what each holds: sessions,
                 open status polls, requests to the PKI, issued identities), a request
                 moves the request counter, and the pods carry the prometheus.io annotations
  --ok-flow      (or SMOKE_OK_FLOW=1; off by default) also: certificate, signature and
                 authentication of account 01 end OK; the leaf chains to the PKI's root and its
                 OCSP responder answers "good", both checked with the openssl inside the PKI's
                 own pod (kubectl exec); the mock's CertificateProfileSpec runs against the
                 lab PKI, in the lab's copy of the mock (scripts/build-mid.sh). It fails until
                 the PKI that runs has the Mobile-ID issuer the mock is configured with.
                 The Smart-ID v3 mock answers the signing certificate of one of its OK
                 accounts, and the certificate names the lab PKI's issuer.

Nothing here calls SK's DEMO service: every address is the kind node's.

Usage: smoke.py [--ok-flow]
Environment: LAB_NODE (default: the host of $ARGOCD_SERVER, else of the kubeconfig's server),
LAB_NS (default: the kubeconfig's namespace, else test-government), MID_HOME, TSL_HOME.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

MOCK = "mobile-id-mock"
PKI = "eid-test-pki"
# The label app.kubernetes.io/name of the PKI's pods is its chart's name, not the Service's.
PKI_CHART = "ee-eid-test-pki"
# The Smart-ID mock (API v2) and its store: two Deployments of one chart, told apart by the
# label app.kubernetes.io/component.
SID = "sid-mock"
SID_STORE = "sid-mock-redis"
# The Smart-ID mock of API v3: another program than the v2 one, one Deployment, no store. Its
# accounts are the mock's own list (TestAccounts in its repository); the relying party is read
# from the Deployment's environment, as the Mobile-ID mock's is.
SID3 = "smart-id-mock"
SID3_OK = "PNOEE-40504040001-DEM2-Q"
SID3_REFUSED = "PNOEE-30403039917-MOCK-Q"
# The trust list server, and the file of its checkout that the lab serves as it is
# (scripts/stage-chart.sh puts it into the chart's values).
TSL = "tsl-test-server"
TSL_AS_IT_IS = "test-tl-EE_T-31-sk-ocsp-2011-withdrawn.xml.template"
# Accounts of the mock's own list (src/main/resources/users.json in its repository) and the
# relying party of SK's DEMO environment, which the mock does not check.
SID_OK = "PNOEE-30303039914"
SID_REFUSED = "PNOEE-30403039917"
# The CA of the lab PKI the mock takes its certificates from (sid-mock.config.pki-url).
SID_ISSUER = "EID-Q 2024E"
SID_RP = {"relyingPartyUUID": "00000000-0000-0000-0000-000000000000", "relyingPartyName": "DEMO"}
# The mock's own accounts, as scripts/e2e.sh has them: Estonia, account NN.
IDENTITY = {"01": "30001010015", "05": "30001010059", "07": "30001010070"}
# A SHA-256 value as the mock's fixtures have it; the mock signs it and does not hash again.
HASH = {"hash": "93cSRnvwjUDaYV6W/mt+H4+l7cvIIRgNOnQRwWv0X8Q=", "hashType": "SHA256", "language": "ENG"}

# The kind node is reached directly, whatever proxy the environment names.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fail(message):
    print(f"smoke: FAILED: {message}", file=sys.stderr)
    sys.exit(1)


def step(title):
    print(f"\n== smoke: {title}")


def kubectl(*args, stdin=None, check=True):
    done = subprocess.run(["kubectl", *args], input=stdin, capture_output=True, text=True)
    if check and done.returncode != 0:
        fail(f"kubectl {' '.join(args)}: {done.stderr.strip() or done.stdout.strip()}")
    return done


def request(method, url, body=None, timeout=60):
    """Returns (status, body text). An HTTP error status is an answer, not an exception."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with OPENER.open(req, timeout=timeout) as answer:
            return answer.status, answer.read().decode(errors="replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(errors="replace")
    except OSError as error:
        fail(f"{method} {url}: {error}")


def expect(what, http_status, text, want_status, **members):
    if http_status != want_status:
        fail(f"{what}: HTTP {http_status}, expected {want_status}: {text}")
    if members:
        answer = json.loads(text)
        for name, value in members.items():
            if answer.get(name) != value:
                fail(f"{what}: {name} is {answer.get(name)!r}, expected {value!r}: {text}")
        return answer
    return None


def node_host():
    if os.environ.get("LAB_NODE"):
        return os.environ["LAB_NODE"]
    if os.environ.get("ARGOCD_SERVER"):
        return os.environ["ARGOCD_SERVER"].split(":")[0]
    server = kubectl("config", "view", "--minify", "--output", "jsonpath={.clusters[0].cluster.server}").stdout
    host = urllib.parse.urlsplit(server).hostname
    if not host:
        fail("no kind node known: set LAB_NODE to <cluster>-control-plane")
    return host


def namespace():
    if os.environ.get("LAB_NS"):
        return os.environ["LAB_NS"]
    found = kubectl("config", "view", "--minify", "--output", "jsonpath={..namespace}", check=False).stdout.strip()
    return found or "test-government"


def node_port(ns, service, port_name):
    spec = json.loads(kubectl("--namespace", ns, "get", "service", service, "--output", "json").stdout)
    for port in spec["spec"]["ports"]:
        if port["name"] == port_name:
            if "nodePort" not in port:
                fail(f"Service {service} has no node port for {port_name}: was the chart rendered with values-kind.yaml?")
            return port["nodePort"]
    fail(f"Service {service} has no port {port_name}")


def mock_environment(ns, deployment=MOCK, what="the mock"):
    spec = json.loads(kubectl("--namespace", ns, "get", "deployment", deployment, "--output", "json").stdout)
    container = spec["spec"]["template"]["spec"]["containers"][0]
    print(f"{what}'s pod runs {container['image']}")
    return {entry["name"]: entry.get("value", "") for entry in container.get("env", [])}


def pod_is_sound(ns, what, chart, component=None):
    """One pod, ready, never restarted, not root, read-only root: read from the API, because a
    buildpack image has no `id` to run in the container."""
    selector = f"app.kubernetes.io/name={chart}" + (f",app.kubernetes.io/component={component}" if component else "")
    pods = json.loads(kubectl("--namespace", ns, "get", "pods", "--selector", selector,
                              "--field-selector", "status.phase=Running", "--output", "json").stdout)["items"]
    if len(pods) != 1:
        fail(f"{len(pods)} running pods of {what}, not exactly one")
    pod = pods[0]
    state = pod["status"]["containerStatuses"][0]
    if not state["ready"]:
        fail(f"the pod of {what} is not ready")
    if state["restartCount"] != 0:
        fail(f"the container of {what} was restarted {state['restartCount']} times")
    pod_context = pod["spec"].get("securityContext", {})
    container_context = pod["spec"]["containers"][0].get("securityContext", {})
    if container_context.get("readOnlyRootFilesystem") is not True:
        fail(f"the root file system of {what} is not read-only")
    if pod_context.get("runAsNonRoot") is not True:
        fail(f"the pod of {what} does not demand a non-root user")
    if container_context.get("capabilities") != {"drop": ["ALL"]}:
        fail(f"the container of {what} keeps or adds a capability")
    print(f"{what}: one pod, ready, 0 restarts, runAsNonRoot, runAsUser {pod_context.get('runAsUser')}, "
          f"read-only root, no capability, image {pod['spec']['containers'][0]['image']}")


def person(env, account):
    return {"relyingPartyUUID": env["RP_UUID"], "relyingPartyName": env["RP_NAME"],
            "phoneNumber": f"+372009000{account}", "nationalIdentityNumber": IDENTITY[account]}


def session_result(mid, env, flow, account, result):
    status, text = request("POST", f"{mid}/mid-api/{flow}", {**person(env, account), **HASH})
    expect(f"{flow} of account {account}", status, text, 200)
    session = json.loads(text).get("sessionID")
    if not session:
        fail(f"{flow} of account {account} answered no sessionID: {text}")
    status, text = request("GET", f"{mid}/mid-api/{flow}/session/{session}?timeoutMs=20000")
    answer = expect(f"status of the {flow} of account {account}", status, text, 200, state="COMPLETE", result=result)
    print(f"{flow} of account {account}: {result}")
    return answer


def sid_session(sid, flow, account, body, end_result):
    """Starts a session of the Smart-ID mock and polls it to its end. Returns the answer."""
    status, text = request("POST", f"{sid}/smart-id-rp/v2/{flow}/etsi/{account}", {**SID_RP, **body})
    expect(f"Smart-ID {flow} of {account}", status, text, 200)
    session = json.loads(text).get("sessionID")
    if not session:
        fail(f"Smart-ID {flow} of {account} answered no sessionID: {text}")
    status, text = request("GET", f"{sid}/smart-id-rp/v2/session/{session}?timeoutMs=20000")
    answer = expect(f"status of the Smart-ID {flow} of {account}", status, text, 200, state="COMPLETE")
    if answer.get("result", {}).get("endResult") != end_result:
        fail(f"Smart-ID {flow} of {account}: result is {answer.get('result')!r}, expected endResult {end_result}")
    print(f"Smart-ID {flow} of {account}: {end_result}")
    return answer


def smart_id_mock(sid):
    status, text = request("GET", f"{sid}/users")
    expect("the Smart-ID mock's /users", status, text, 200)
    users = json.loads(text)
    print(f"/users lists {len(users)} accounts")
    answer = sid_session(sid, "certificatechoice", SID_OK, {"certificateLevel": "QUALIFIED"}, "OK")
    document = answer["result"].get("documentNumber")
    if document != f"{SID_OK}-MOCK-Q":
        fail(f"the certificate choice of {SID_OK} answered document number {document!r}")
    if not answer.get("cert", {}).get("value"):
        fail(f"the certificate choice of {SID_OK} answered no certificate")
    # The issuer's name stands in the certificate as text: the lab PKI's CA, not the one of the
    # keystores built into the mock's image.
    if SID_ISSUER.encode() not in base64.b64decode(answer["cert"]["value"]):
        fail(f"the certificate of {SID_OK} does not name {SID_ISSUER!r}: it is not from the lab PKI")
    print(f"the certificate names {SID_ISSUER}: issued by the lab PKI")
    print(f"document number {document}, a certificate of level {answer['cert'].get('certificateLevel')}")
    sid_session(sid, "authentication", SID_REFUSED,
                {"certificateLevel": "QUALIFIED", "hash": HASH["hash"], "hashType": HASH["hashType"],
                 "allowedInteractionsOrder": [{"type": "displayTextAndPIN", "displayText60": "smoke"}]},
                "USER_REFUSED")
    status, text = request("GET", f"{sid}/smart-id-rp/v2/session/00000000-0000-0000-0000-000000000000")
    expect("a Smart-ID session that does not exist", status, text, 404)
    print("a session that does not exist: 404")


def smart_id_v3_mock(sid3, env):
    """The Smart-ID v3 mock without a certificate: nothing here makes it ask the PKI."""
    if env.get("PKI_BASE_URL") != f"http://{PKI}:8082":
        fail(f"the Smart-ID v3 mock's PKI_BASE_URL is {env.get('PKI_BASE_URL')!r}, not the lab PKI's management API")
    print(f"PKI_BASE_URL is {env['PKI_BASE_URL']}: the lab PKI")
    status, text = request("GET", f"{sid3}/health")
    expect("the Smart-ID v3 mock's /health", status, text, 200, status="ok")
    status, text = request("GET", f"{sid3}/openapi.json")
    expect("the Smart-ID v3 mock's /openapi.json", status, text, 200)
    paths = json.loads(text).get("paths", {})
    if not any(path.startswith("/smart-id-rp/v3/") for path in paths):
        fail("the Smart-ID v3 mock's /openapi.json describes no path under /smart-id-rp/v3/")
    status, text = request("GET", f"{sid3}/admin/accounts")
    expect("the Smart-ID v3 mock's /admin/accounts", status, text, 200)
    accounts = json.loads(text).get("accounts", [])
    results = {account.get("documentNumber"): account.get("endResult") for account in accounts}
    if results.get(SID3_OK) != "OK" or results.get(SID3_REFUSED) != "USER_REFUSED":
        fail(f"/admin/accounts does not list {SID3_OK} as OK and {SID3_REFUSED} as USER_REFUSED")
    print(f"/health, /openapi.json ({len(paths)} paths), /admin/accounts ({len(accounts)} accounts)")
    rp = {"relyingPartyUUID": env.get("RP_UUID", ""), "relyingPartyName": env.get("RP_NAME", "")}
    status, text = request("POST", f"{sid3}/smart-id-rp/v3/authentication/notification/document/{SID3_REFUSED}", rp)
    expect(f"Smart-ID v3 authentication of {SID3_REFUSED}", status, text, 200)
    session = json.loads(text).get("sessionID")
    if not session:
        fail(f"Smart-ID v3 authentication of {SID3_REFUSED} answered no sessionID: {text}")
    status, text = request("GET", f"{sid3}/smart-id-rp/v3/session/{session}?timeoutMs=20000")
    answer = expect(f"status of the Smart-ID v3 authentication of {SID3_REFUSED}", status, text, 200, state="COMPLETE")
    if answer.get("result", {}).get("endResult") != "USER_REFUSED":
        fail(f"Smart-ID v3 authentication of {SID3_REFUSED}: result is {answer.get('result')!r}, expected endResult USER_REFUSED")
    if answer.get("cert") or answer.get("signature"):
        fail(f"the refused Smart-ID v3 authentication of {SID3_REFUSED} carries a certificate or a signature")
    print(f"Smart-ID v3 authentication of {SID3_REFUSED}: USER_REFUSED")
    status, text = request("GET", f"{sid3}/smart-id-rp/v3/session/00000000-0000-0000-0000-000000000000")
    expect("a Smart-ID v3 session that does not exist", status, text, 404)
    print("a session that does not exist: 404")


def smart_id_v3_certificate(sid3, env):
    """The signing certificate of an OK account: the mock asks the lab PKI for it, and the PKI
    makes two RSA-6144 keys for an identity it has not seen, inside this one request: it gets
    five minutes."""
    status, text = request("POST", f"{sid3}/smart-id-rp/v3/signature/certificate/{SID3_OK}",
                           {"relyingPartyUUID": env.get("RP_UUID", ""), "relyingPartyName": env.get("RP_NAME", "")},
                           timeout=300)
    answer = expect(f"Smart-ID v3 certificate of {SID3_OK}", status, text, 200, state="OK")
    certificate = answer.get("cert") or {}
    if not certificate.get("value"):
        fail(f"the Smart-ID v3 certificate of {SID3_OK} has no value")
    # The issuer's name stands in the certificate as text, as for the v2 mock's.
    if SID_ISSUER.encode() not in base64.b64decode(certificate["value"]):
        fail(f"the Smart-ID v3 certificate of {SID3_OK} does not name {SID_ISSUER!r}: it is not from the lab PKI")
    print(f"Smart-ID v3 certificate of {SID3_OK}: level {certificate.get('certificateLevel')}, names {SID_ISSUER}: issued by the lab PKI")


def request_bytes(url):
    """Returns (status, content type, body bytes) of a GET."""
    try:
        with OPENER.open(urllib.request.Request(url), timeout=60) as answer:
            return answer.status, answer.headers.get("Content-Type", ""), answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type", ""), error.read()
    except OSError as error:
        fail(f"GET {url}: {error}")


def trust_list_server(ns, tsl):
    status, text = request("GET", f"{tsl}/actuator/health/readiness")
    expect("the trust list server's readiness", status, text, 200, status="UP")
    # Where the list of lists has to point: the Service's address inside the cluster, which the
    # chart gives the server as TSL_BASE_URL.
    deployment = json.loads(kubectl("--namespace", ns, "get", "deployment", TSL, "--output", "json").stdout)
    env = {entry["name"]: entry.get("value", "") for entry in deployment["spec"]["template"]["spec"]["containers"][0]["env"]}
    base_url = env.get("TSL_BASE_URL", "")
    if base_url != f"http://{TSL}.{ns}.svc:8080":
        fail(f"TSL_BASE_URL is {base_url!r}, not the Service's address")
    for name in ("lotl.xml", "EE_T.xml"):
        status, media_type, body = request_bytes(f"{tsl}/{name}")
        if status != 200 or not media_type.startswith("application/xml"):
            fail(f"/{name}: HTTP {status}, {media_type!r}")
        if b"<ds:Signature" not in body:
            fail(f"/{name} is not signed")
        if b"<TSLVersionIdentifier>5</TSLVersionIdentifier>" not in body:
            fail(f"/{name} is not a version 5 list: the placeholder was not replaced")
        print(f"/{name}: {len(body)} bytes, signed, version 5")
        if name == "lotl.xml" and f"<TSLLocation>{base_url}/EE_T.xml</TSLLocation>".encode() not in body:
            fail(f"/lotl.xml does not point at {base_url}/EE_T.xml")
    print(f"/lotl.xml points at {base_url}/EE_T.xml")
    status, _, body = request_bytes(f"{tsl}/as-it-is.xml")
    if status != 200:
        fail(f"/as-it-is.xml: HTTP {status}")
    original = os.path.join(os.environ.get("TSL_HOME", ""), "examples", TSL_AS_IT_IS)
    if os.path.isfile(original):
        with open(original, "rb") as handle:
            if hashlib.sha256(body).digest() != hashlib.sha256(handle.read()).digest():
                fail(f"/as-it-is.xml is not byte for byte {original}")
        print(f"/as-it-is.xml: {len(body)} bytes, byte for byte examples/{TSL_AS_IT_IS}")
    else:
        print(f"/as-it-is.xml: {len(body)} bytes; not compared: TSL_HOME is not the server's checkout")
    status, _, _ = request_bytes(f"{tsl}/no-such-list.xml")
    if status != 404:
        fail(f"a list that does not exist: HTTP {status}, expected 404")
    print("a list that does not exist: 404")


# What every component's metrics have in common, and what each adds (the READMEs of the five
# repositories, "Metrics"). The Smart-ID v3 mock has no bound on its store and counts no open
# poll, so it has one of the session names. The Mobile-ID mock times its requests to the PKI from the first
# one on, which only an OK flow is sure to make.
METRICS_COMMON = ("http_server_requests_seconds_bucket", "http_server_requests_seconds_count",
                  "process_cpu_seconds_total", "process_resident_memory_bytes")
METRICS_JVM = ("jvm_memory_used_bytes",)
METRICS_SESSIONS = ("mock_sessions_live", "mock_status_polls_open")


def metric_names(text):
    return {line.split("{")[0].split(" ")[0] for line in text.splitlines() if line and not line.startswith("#")}


def requests_counted(text):
    return sum(float(line.rsplit(" ", 1)[1]) for line in text.splitlines()
               if line.startswith("http_server_requests_seconds_count"))


def metrics_of(what, url, names, counted_url):
    """The endpoint answers with the names, and a request to counted_url is counted."""
    status, text = request("GET", url)
    if status != 200:
        fail(f"{what}: GET {url} answered HTTP {status}")
    missing = [name for name in names if name not in metric_names(text)]
    if missing:
        fail(f"{what}: {url} has no {', '.join(missing)}")
    before = requests_counted(text)
    request("GET", counted_url)
    after = requests_counted(request("GET", url)[1])
    if after < before + 1:
        fail(f"{what}: a request to {counted_url} did not move http_server_requests_seconds_count ({before} -> {after})")
    print(f"{what}: {url}: {len(metric_names(text))} names, the request counter moved {before:.0f} -> {after:.0f}")
    return text


def scrape_annotations(ns, what, chart, component=None):
    selector = f"app.kubernetes.io/name={chart}" + (f",app.kubernetes.io/component={component}" if component else "")
    pods = json.loads(kubectl("--namespace", ns, "get", "pods", "--selector", selector, "--output", "json").stdout)["items"]
    running = [pod for pod in pods if not pod["metadata"].get("deletionTimestamp")]
    for pod in running:
        annotations = pod["metadata"].get("annotations", {})
        if annotations.get("prometheus.io/scrape") != "true" or not annotations.get("prometheus.io/port") \
                or not annotations.get("prometheus.io/path"):
            fail(f"{what}: the pod has no prometheus.io/scrape, port and path annotations: {annotations}")
    if not running:
        fail(f"{what}: no pod to read the annotations of")
    annotations = running[0]["metadata"]["annotations"]
    print(f"{what}: scraped at :{annotations['prometheus.io/port']}{annotations['prometheus.io/path']}")


def metrics(ns, mid, sid, sid3, tsl, pki_http, pki_metrics, with_ok_flow):
    mock_pki = ("mock_pki_requests_seconds_count",)
    metrics_of("the mock", f"{mid}/metrics",
               METRICS_COMMON + METRICS_JVM + METRICS_SESSIONS + ("mock_sessions_evicted_total",)
               + (mock_pki if with_ok_flow else ()), f"{mid}/health")
    metrics_of("the Smart-ID mock", f"{sid}/prometheus",
               METRICS_COMMON + METRICS_JVM + METRICS_SESSIONS + mock_pki, f"{sid}/users")
    metrics_of("the Smart-ID v3 mock", f"{sid3}/metrics",
               METRICS_COMMON + METRICS_JVM + ("mock_sessions_live",) + mock_pki, f"{sid3}/health")
    metrics_of("the trust list server", f"{tsl}/actuator/prometheus", METRICS_COMMON + METRICS_JVM, f"{tsl}/lotl.xml")
    metrics_of("the PKI", f"{pki_metrics}/metrics", METRICS_COMMON + ("pki_identities_issued", "pki_ocsp_responder_up"),
               f"{pki_http}/trust/community-roots.pem")
    scrape_annotations(ns, "the mock", MOCK)
    scrape_annotations(ns, "the PKI", PKI_CHART)
    scrape_annotations(ns, "the Smart-ID mock", SID, "mock")
    scrape_annotations(ns, "the trust list server", TSL)
    scrape_annotations(ns, "the Smart-ID v3 mock", SID3)


def ok_flow(ns, mid, env, pki_management):
    ca = env["PKI_CA"]
    status, text = request("POST", f"{mid}/mid-api/certificate", person(env, "01"))
    answer = expect("certificate of account 01", status, text, 200, result="OK")
    leaf = base64.encodebytes(base64.b64decode(answer["cert"])).decode()
    leaf_pem = f"-----BEGIN CERTIFICATE-----\n{leaf}-----END CERTIFICATE-----\n"
    print("certificate of account 01: OK")
    for flow in ("signature", "authentication"):
        answer = session_result(mid, env, flow, "01", "OK")
        if not (answer.get("signature") or {}).get("value"):
            fail(f"the {flow} of account 01 has no signature")
    if not answer.get("cert"):
        fail("the authentication of account 01 has no certificate")

    step("the leaf's chain and OCSP, with the openssl in the PKI's pod")
    # The addresses in the certificate resolve inside the cluster, so the check runs there:
    # the leaf under the CA the mock was given, under a root the PKI publishes; then the OCSP
    # responder the certificate itself names.
    check = f"""
set -eu
ca={ca}
out=/pki/out
work=$(mktemp -d)
cat > "$work/leaf.pem"
openssl verify -CAfile "$out/trust/community-roots.pem" -untrusted "$out/ca/$ca/$ca.crt" "$work/leaf.pem"
uri=$(openssl x509 -in "$work/leaf.pem" -noout -ocsp_uri)
echo "OCSP address in the certificate: $uri"
case $uri in "$PKI_OCSP_BASE"/*) ;; *) echo "not under PKI_OCSP_BASE=$PKI_OCSP_BASE" >&2; exit 1 ;; esac
openssl ocsp -issuer "$out/ca/$ca/$ca.crt" -cert "$work/leaf.pem" -CAfile "$out/trust/community-cas.pem" -url "$uri" > "$work/ocsp.txt" 2>&1 || {{ cat "$work/ocsp.txt"; exit 1; }}
cat "$work/ocsp.txt"
grep -q 'leaf.pem: good' "$work/ocsp.txt"
grep -q 'Response verify OK' "$work/ocsp.txt"
rm -rf "$work"
"""
    done = kubectl("--namespace", ns, "exec", "--stdin", f"deployment/{PKI}", "--", "/bin/bash", "-c", check,
                   stdin=leaf_pem, check=False)
    print(done.stdout.strip())
    if done.returncode != 0:
        fail(f"the chain or the OCSP answer of the mock's certificate: {done.stderr.strip()}")

    step("the profile of a PKI leaf against DEMO's (the mock's CertificateProfileSpec)")
    lab = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    copy = os.path.join(lab, ".devbox", "build", "mobile-id-mock")
    if not os.path.isfile(os.path.join(copy, "gradlew")):
        fail(f"no copy of the mock in {copy}: run `devbox run build-mid` first")
    java = subprocess.run(["sh", "-c", 'dirname "$(dirname "$(readlink -f "$(command -v java)")")"'],
                          capture_output=True, text=True).stdout.strip()
    # The spec asks the PKI for a leaf and reads the fixtures in the mock's sources. The test
    # task leaves out the one spec that calls DEMO, whatever is passed here (build.gradle.kts).
    gradle = subprocess.run(["sh", "./gradlew", "--no-daemon", "--console=plain", "test", "--rerun",
                             "--tests", "*CertificateProfileSpec"], cwd=copy,
                            env={**os.environ, "JAVA_HOME": java, "MID_PKI_BASE_URL": pki_management, "MID_PKI_CA": ca})
    if gradle.returncode != 0:
        fail("CertificateProfileSpec against the lab PKI")


def main():
    arguments = sys.argv[1:]
    if any(argument not in ("--ok-flow",) for argument in arguments):
        print("usage: smoke.py [--ok-flow]", file=sys.stderr)
        sys.exit(2)
    with_ok_flow = "--ok-flow" in arguments or os.environ.get("SMOKE_OK_FLOW") == "1"
    mid_home = os.environ.get("MID_HOME", "")

    step("the cluster")
    node, ns = node_host(), namespace()
    for deployment in (PKI, MOCK, SID_STORE, SID, SID3, TSL):
        kubectl("--namespace", ns, "rollout", "status", f"deployment/{deployment}", "--timeout", "180s")
    mid = f"http://{node}:{node_port(ns, MOCK, 'http')}"
    sid = f"http://{node}:{node_port(ns, SID, 'http')}"
    pki_http = f"http://{node}:{node_port(ns, PKI, 'http')}"
    pki_management = f"http://{node}:{node_port(ns, PKI, 'management')}"
    pki_metrics = f"http://{node}:{node_port(ns, PKI, 'metrics')}"
    sid3 = f"http://{node}:{node_port(ns, SID3, 'http')}"
    tsl = f"http://{node}:{node_port(ns, TSL, 'http')}"
    print(f"namespace {ns}; the mock at {mid}; the PKI at {pki_http} and {pki_management}; the Smart-ID mock at {sid}; "
          f"the Smart-ID v3 mock at {sid3}; the trust list server at {tsl}")
    env = mock_environment(ns)
    sid3_env = mock_environment(ns, SID3, "the Smart-ID v3 mock")
    pod_is_sound(ns, "the mock", MOCK)
    pod_is_sound(ns, "the PKI", PKI_CHART)
    pod_is_sound(ns, "the Smart-ID mock", SID, "mock")
    pod_is_sound(ns, "the Smart-ID mock's store", SID, "redis")
    pod_is_sound(ns, "the Smart-ID v3 mock", SID3)
    pod_is_sound(ns, "the trust list server", TSL)

    step("/health and /mid-api/version")
    status, text = request("GET", f"{mid}/health")
    expect("/health", status, text, 200, status="ok")
    status, text = request("GET", f"{mid}/mid-api/version")
    expect("/mid-api/version", status, text, 200)
    print(text)
    version_file = os.path.join(mid_home, "src", "main", "resources", "demo-version.txt")
    if os.path.isfile(version_file):
        with open(version_file, encoding="utf-8") as handle:
            if text.strip() != handle.read().strip():
                fail(f"/mid-api/version is not {version_file}")
        print("equal to the mock's demo-version.txt")
    else:
        print("not compared: MID_HOME is not the mock's checkout")

    step("failure accounts")
    status, text = request("POST", f"{mid}/mid-api/certificate", person(env, "05"))
    expect("certificate of account 05", status, text, 200, result="NOT_FOUND")
    print("certificate of account 05: NOT_FOUND")
    session_result(mid, env, "signature", "07", "USER_CANCELLED")
    session_result(mid, env, "authentication", "07", "USER_CANCELLED")

    step("the PKI")
    status, text = request("GET", f"{pki_management}/health")
    expect("the PKI's /health", status, text, 200)
    status, text = request("GET", f"{pki_http}/trust/community-roots.pem")
    expect("the PKI's trust bundle", status, text, 200)
    print(f"management API answers; /trust/community-roots.pem has {text.count('BEGIN CERTIFICATE')} certificates")
    status, text = request("GET", f"{pki_http}/certs/{env['PKI_CA']}.crt")
    print(f"the mock's issuing CA {env['PKI_CA']}: " + ("published by the PKI" if status == 200 else
          f"NOT in this PKI (HTTP {status}): an OK flow answers 500 until it is"))

    step("the Smart-ID mock (API v2)")
    smart_id_mock(sid)

    step("the Smart-ID v3 mock (API v3)")
    smart_id_v3_mock(sid3, sid3_env)

    step("the trust list server")
    trust_list_server(ns, tsl)

    if with_ok_flow:
        step("OK flows with certificates of the lab PKI (--ok-flow)")
        ok_flow(ns, mid, env, pki_management)
        step("the Smart-ID v3 mock's certificate from the lab PKI (--ok-flow)")
        smart_id_v3_certificate(sid3, sid3_env)
    else:
        step("OK flows: SWITCHED OFF")
        print("Not run: the OK flows, the chain, OCSP and the profile of the certificate (--ok-flow).")

    step("metrics")
    metrics(ns, mid, sid, sid3, tsl, pki_http, pki_metrics, with_ok_flow)

    print("\n== smoke: all checks passed" + ("" if with_ok_flow else " (the OK flows are switched off)"))


if __name__ == "__main__":
    main()
