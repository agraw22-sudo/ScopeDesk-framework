"""Signed, finite field checks. Never import third-party code."""
import json
from .core import require, FIELDS
from . import audit, team
from importlib.metadata import entry_points


def status_review(report):
    groups = {}
    for e in report["evidence"]:
        groups.setdefault((e["method"],e["url"]),[]).append((e["id"],e["role"],e["status"]))
    return [{"method":method,"asset":url,"observations":observations,
             "different_statuses":len({s for _,_,s in observations}) > 1}
            for (method,url),observations in groups.items()]


def available():
    return {p.name:p for p in entry_points(group="scopedesk.review") if p.name!="status"}


def run(name,report):
    if name == "status":
        return status_review(report)
    raise ValueError("Use the workspace plugin manager for installed extensions")


PUBLIC_KEY = bytes.fromhex("54a82d80e14bacf8fb8619bf34943b0e1ca794f36140ec3b3bbdd5d9c387fa31")
CATALOG = {'classification': {1: {'manifest': {'api': '0.9',
                                     'dependencies': [],
                                     'name': 'classification',
                                     'read': ['classification', 'CWE', 'severity'],
                                     'version': 1},
                        'signature': '70726953d3af58c2a6cca9c33f29a1ea2e34f7cf3ba5262b071c5c47ba9f666e5060ebb9e8beddf92804f5ff52be0a676fa861d2fa8af04e6ba9627b09c77a01'},
                    2: {'manifest': {'api': '0.9',
                                     'dependencies': [],
                                     'name': 'classification',
                                     'read': ['classification', 'CWE', 'severity', 'CVSS justification'],
                                     'version': 2},
                        'signature': 'ec8eeda7a47d1e3da84a4a6af5432790383413a28feccf7198fe77662a83c3094d5b38eca337d4906376c48dd5f5c733442c13675c668dbdb5e8f2515544070d'}},
 'editorial': {1: {'manifest': {'api': '0.9',
                                'dependencies': [],
                                'name': 'editorial',
                                'read': ['title', 'summary'],
                                'version': 1},
                   'signature': 'cae54fa320f3c4d04b42c594ab65bb4dd7fddec91b70416f59c31fc108ee2e1ac005eb81ec58e7bec01c3ebe8f01f8828709d8edde69e1d3ed8b25137155ac04'},
               2: {'manifest': {'api': '0.9',
                                'dependencies': [],
                                'name': 'editorial',
                                'read': ['title', 'summary', 'limitations'],
                                'version': 2},
                   'signature': '99fde41b0e5cc0871eb8752881b30fa2f721c61b53905a609b874580315bb30d4712b88c0a2217ae550e2ef8abda7b14c397179237031637fdb78d14dfee5703'}},
 'handoff': {1: {'manifest': {'api': '0.9',
                              'dependencies': [],
                              'name': 'handoff',
                              'read': ['expected', 'observed', 'impact'],
                              'version': 1},
                 'signature': '7931cb7458477089269da87395684ebc3b8fce068e2d82755e35ec26a4bf729060aa9e62e33730ddcdcbe70a085bf858d87690ff05cdd371e40014a4220bd30d'},
             2: {'manifest': {'api': '0.9',
                              'dependencies': [],
                              'name': 'handoff',
                              'read': ['expected', 'observed', 'impact', 'remediation'],
                              'version': 2},
                 'signature': '5d72ab9049fe5d7a11e48b2eb3a1df81151bb5764cb2f0072e0bc16c09dd47acca505096a9c760f3aac2773397536b790599833c0247eacce5a3909dcbef4601'}}}


def verify(package):
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.exceptions import InvalidSignature
    except ImportError as exc:
        raise ValueError("Install the full extra for signed checklists") from exc
    require(isinstance(package,dict) and set(package)=={"manifest","signature"}, "Invalid package")
    spec = package["manifest"]
    raw = json.dumps(spec,sort_keys=True,separators=(",",":")).encode()
    try:
        Ed25519PublicKey.from_public_bytes(PUBLIC_KEY).verify(bytes.fromhex(package["signature"]),raw)
    except (TypeError,InvalidSignature,ValueError) as exc:
        raise ValueError("Invalid signature") from exc
    require(set(spec)=={"name","read","dependencies","version","api"} and spec["api"]=="0.9"
            and spec["dependencies"]==[] and 0 < len(spec["read"]) <= len(FIELDS)
            and all(field in FIELDS for field in spec["read"]), "Incompatible permissions")
    return spec


def catalog(w):
    installed = w.config("registry",{})
    items = {"status":{"type":"built-in","installed":True}}
    for name, versions in CATALOG.items():
        items[name] = dict(installed=name in installed, active=installed.get(name),
                           releases=[p["manifest"] for p in versions.values()])
    return items


def change(w, action, name, approved=False, version=None):
    audit.guard(w,"manage",approved)
    require(name in CATALOG, "Unknown package")
    with w.db:
        w.db.execute("BEGIN IMMEDIATE")
        registry = w.config("registry",{})
        old = registry.get(name)
        blocked = w.config("revoked",[])
        if action in ("remove","revoke"):
            require(old,"Not installed")
            if action=="revoke":
                blocked.append([name,old])
                w.db.execute("INSERT OR REPLACE INTO config VALUES('revoked',?)",(json.dumps(blocked),))
            del registry[name]
        else:
            require(action in ("install","update","rollback"),"Unknown action")
            require((old is None)==(action=="install"),"Check installed version")
            require(version in CATALOG[name] and [name,version] not in blocked,"Unavailable or revoked")
            if old:
                require(version > old if action=="update" else version < old,"Wrong version direction")
            spec = verify(CATALOG[name][version])
            require((spec["name"],spec["version"])==(name,version),"Manifest mismatch")
            registry[name]=version
        w.db.execute("INSERT OR REPLACE INTO config VALUES('registry',?)",(json.dumps(registry),))
        w.event(f"plugin {action} {name} {old} to {registry.get(name)}")
        team.notify(w,"Permissions",f"{name} {action} approved")


def checklist(w,name,report):
    audit.guard(w,"read",True)
    version = w.config("registry",{}).get(name)
    require(version in CATALOG.get(name,{}) and [name,version] not in w.config("revoked",[]),"No grant")
    spec = verify(CATALOG[name][version])
    require((spec["name"],spec["version"])==(name,version),"Manifest mismatch")
    fields = spec["read"]
    missing = [k for k in fields if not report[k].strip()]
    with w.db:
        w.event(f"checked {name} v{version}")
    return {"checked":fields,"missing":missing}
