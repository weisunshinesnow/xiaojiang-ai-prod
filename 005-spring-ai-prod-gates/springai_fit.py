# -*- coding: utf-8 -*-
"""Spring AI 接不接得进：读 pom.xml，给三档结论。

用法：
    python springai_fit.py --pom pom.xml
    python springai_fit.py --pom service-a/pom.xml --pom service-b/pom.xml
    python springai_fit.py --pom pom.xml --json      # 给 CI 用

退出码：全部"能接"→ 0；只要有一份接不上或只能停 1.x → 1（CI 直接拿这个判）。
可直接复现的样例：本目录 fixtures/ 下三份 pom（2.7 / 3.5 / 4.1）。

只看四件事：JDK、Spring Boot、Spring Cloud、Jackson。
判定口径（2026-12 核对过官方发布记录）：
    JDK < 17                      → 接不上（Boot 4 的硬门槛）
    Boot 4.1 / 4.2                → 能接 Spring AI 2.x
    Boot 4.0                      → 能接，但 OSS 支持 2026-12-31 到期，建议先升 4.1
    Boot 3.x                      → 只能停在 Spring AI 1.x（3.5 的 OSS 支持 2026-06-30 已结束）
    Boot 2.x                      → 两条线都接不上（1.x 也要 Boot 3.x），走侧车
"""
import argparse
import datetime as dt
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NS = "{http://maven.apache.org/POM/4.0.0}"
TODAY = dt.date.today()
END = {  # 各条线的 OSS 支持结束日（官方发布记录）
    "3.5": dt.date(2026, 6, 30),
    "4.0": dt.date(2026, 12, 31),
    "4.1": dt.date(2027, 7, 31),
    "4.2": dt.date(2027, 12, 31),
}


def tag(node, name):
    return (node.findtext(NS + name) or "").strip() if node is not None else ""


def ver_tuple(v):
    nums = re.findall(r"\d+", v or "")
    return tuple(int(x) for x in nums[:3]) if nums else ()


def parse_pom(path: Path):
    root = ET.parse(path).getroot()
    props = root.find(NS + "properties")
    parent = root.find(NS + "parent")

    boot = ""
    if parent is not None and tag(parent, "artifactId") == "spring-boot-starter-parent":
        boot = tag(parent, "version")
    for k in ("spring-boot.version", "boot.version"):
        if props is not None and (props.findtext(NS + k) or "").strip():
            boot = (props.findtext(NS + k) or "").strip()

    jdk = ""
    for k in ("java.version", "maven.compiler.release", "maven.compiler.source", "jdk.version"):
        if props is not None and (props.findtext(NS + k) or "").strip():
            jdk = (props.findtext(NS + k) or "").strip()
            break

    cloud, ai, jackson2 = "", "", ""
    # dependencyManagement 里的 dependencies 是嵌套的，直接 iter 全部 dependency 节点最省事
    for d in root.iter(NS + "dependency"):
        aid, v = tag(d, "artifactId"), tag(d, "version")
        if aid in ("spring-cloud-dependencies", "spring-cloud-starter-parent"):
            cloud = v or cloud
        if aid == "spring-ai-bom":
            ai = v or ai
        if aid in ("spring-ai-starter-model-openai", "spring-ai-openai-spring-boot-starter") and v:
            ai = ai or v
        if aid == "jackson-databind" and v.startswith("2."):
            jackson2 = v
    return {"pom": str(path), "jdk": jdk, "boot": boot, "cloud": cloud,
            "spring_ai": ai, "jackson2": jackson2}


def jdk_major(j):
    if not j:
        return None
    if j.startswith("1."):
        return int(j.split(".")[1])
    return int(re.findall(r"\d+", j)[0])


def days_left(ver):
    end = END.get(ver)
    return None if end is None else (end - TODAY).days


def judge(p):
    jdk = jdk_major(p["jdk"])
    boot = ver_tuple(p["boot"])
    bmin = (boot[0], boot[1]) if len(boot) >= 2 else (boot[0], 0) if boot else ()
    notes, blockers = [], []

    if jdk is not None and jdk < 17:
        blockers.append(f"JDK {jdk}：Boot 4 要求 17 起步，2.x 也要求 17")
    if not bmin:
        blockers.append("pom 里没读到 Spring Boot 版本（parent 或 spring-boot.version）")

    verdict, route = "", ""
    if blockers:
        verdict = "接不上"
        route = "侧车：独立 AI 服务跑 4.x + Spring AI 2.x，老系统只加一个 HTTP 客户端"
    elif bmin >= (4, 1):
        verdict = "能接 2.x"
        route = "原地升级：Spring AI 2.0.4 / 2.1.1 + Cloud 2025.1 / 2026.0 + JDK 17+"
        left = days_left(f"{bmin[0]}.{bmin[1]}")
        notes.append(f"这条线 OSS 支持到 {END.get(f'{bmin[0]}.{bmin[1]}')}，还剩 {left} 天")
    elif bmin == (4, 0):
        verdict = "能接 2.x，但站不稳"
        route = "先升到 4.1 再落 Spring AI，别在 4.0 上开工"
        left = days_left("4.0")
        notes.append(f"4.0 的 OSS 支持 {END['4.0']} 到期，只剩 {left} 天")
    elif bmin >= (3, 0):
        verdict = "只能停 1.x"
        route = "Spring AI 1.1.8 / 1.0.9（Boot 3.5 线），或直接排期升 4.1"
        notes.append("3.5 的 OSS 支持 2026-06-30 已结束，最后公开补丁是 3.5.16")
        notes.append("1.x 拿不到 2.x 的工具循环外移、@McpTool、Tool Search")
    else:
        verdict = "接不上"
        route = "侧车"
        notes.append("Spring AI 1.x 也要求 Boot 3.x，2.7 上两条线都没有落点")

    if bmin and bmin >= (4, 0) and p["cloud"]:
        cv = tuple(int(x) for x in re.findall(r"\d+", p["cloud"])[:2])
        if cv and cv < (2025, 1):
            blockers.append(f"Spring Cloud {p['cloud']}：Boot 4 要 2025.1（Oakwood）或 2026.0（Paddington）")
    if p["jackson2"]:
        notes.append(f"pom 里显式钉了 Jackson {p['jackson2']}：2.0 用 Jackson 3，包名从 com.fasterxml 变 tools.jackson")

    return {"pom": p["pom"], "verdict": verdict, "route": route,
            "blockers": blockers, "notes": notes,
            "read": {k: p[k] for k in ("jdk", "boot", "cloud", "spring_ai")}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pom", action="append", required=True, help="pom.xml 路径，可重复")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    out = []
    for s in a.pom:
        path = Path(s)
        if not path.exists():
            print(f"跳过（不存在）：{s}")
            continue
        p = parse_pom(path)
        r = judge(p)
        out.append(r)
        if a.json:
            continue
        print(f"\n= {path} =")
        jd = jdk_major(p["jdk"])
        print(f"  JDK {jd if jd else (p['jdk'] or '未声明')}｜Boot {p['boot'] or '未读到'}｜"
              f"Cloud {p['cloud'] or '未引入'}｜Spring AI {p['spring_ai'] or '未引入'}")
        print(f"  判定：{r['verdict']}")
        print(f"  路线：{r['route']}")
        for b in r["blockers"]:
            print(f"    ✗ {b}")
        for n in r["notes"]:
            print(f"    · {n}")
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if all(r["verdict"].startswith("能接") for r in out) else 1


if __name__ == "__main__":
    sys.exit(main())
