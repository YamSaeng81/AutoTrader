"""로컬 Gradle XML 결과를 해시·집계·실패 원문으로 보존한다. 운영 접근은 없다."""
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

source = Path(sys.argv[1])
target = Path(sys.argv[2])
rows = []
for file in sorted(source.glob("TEST-*.xml")):
    root = ET.parse(file).getroot()
    failures = []
    for case in root.findall("testcase"):
        for failure in case.findall("failure") + case.findall("error"):
            failures.append({"test": case.attrib["name"], "message": failure.attrib.get("message"),
                             "details": failure.text})
    rows.append({"file": file.name, "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
                 "name": root.attrib["name"],
                 **{key: int(root.attrib.get(key, 0)) for key in ("tests", "failures", "errors", "skipped")},
                 "failed_cases": failures})
result = {"totals": {key: sum(row[key] for row in rows) for key in ("tests", "failures", "errors", "skipped")},
          "suites": rows}
target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(result["totals"]))
