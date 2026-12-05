"""Installe les modèles Live2D personnels dans l'arbre Open-LLM-VTuber.

Lancé par waifu-setup : python3 install_models.py <STATE> <models.json>

models.json (écrit par le module Home Manager, option services.waifu.models) :
  { "default": "teto" | null,
    "models": { "<nom>": { "path", "model3", "expressions": [fichiers, "" = neutre],
                            "emotionMap", "idleMotions", "lipSync", "kScale", ... } } }

Les fichiers du modèle restent hors du dépôt (licence) : ils sont copiés depuis
`path` dans live2d-models/<nom>/, avec un <nom>.model3.json généré qui déclare
expressions, mouvements et lip sync, puis le modèle est ajouté à model_dict.json.
"""

import json
import re
import shutil
import sys
from pathlib import Path

NEUTRAL = "_waifu_neutral.exp3.json"


def install(state: Path, name: str, spec: dict) -> bool:
    src = Path(spec["path"]).expanduser()
    model3 = src / spec["model3"]
    if not model3.is_file():
        print(f"[modèles] {name} : {model3} introuvable, ignoré.", file=sys.stderr)
        return False

    dest = state / "live2d-models" / name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest, symlinks=False)

    m = json.loads((dest / spec["model3"]).read_text(encoding="utf-8"))
    refs = m.setdefault("FileReferences", {})

    # Paramètres ajoutés à toutes les expressions (une seule est active à la
    # fois) : réglages à garder quelle que soit l'émotion.
    extra = [
        {"Id": p["Id"], "Value": p["Value"], "Blend": p.get("Blend", "Add")}
        for p in spec.get("expressionParams") or []
    ]
    exprs = []
    for i, f in enumerate(spec.get("expressions") or []):
        if not f:
            (dest / NEUTRAL).write_text(
                json.dumps({"Type": "Live2D Expression", "Parameters": []}), encoding="utf-8"
            )
            f = NEUTRAL
        elif not (dest / f).is_file():
            print(f"[modèles] {name} : expression {f} introuvable.", file=sys.stderr)
            exprs.append({"Name": f"e{i:02d}", "File": f})
            continue
        if extra:
            path = dest / f
            e = json.loads(path.read_text(encoding="utf-8"))
            ids = {p["Id"] for p in extra}
            e["Parameters"] = [p for p in e.get("Parameters", []) if p.get("Id") not in ids] + extra
            path.write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
        exprs.append({"Name": f"e{i:02d}_{Path(f).name.split('.')[0]}", "File": f})
    if exprs:
        refs["Expressions"] = exprs

    idle = [f for f in spec.get("idleMotions") or [] if (dest / f).is_file()]
    if idle:
        refs.setdefault("Motions", {})["Idle"] = [{"File": f} for f in idle]

    lip = spec.get("lipSync") or []
    if lip:
        groups = [g for g in m.get("Groups", []) if g.get("Name") != "LipSync"]
        groups.append({"Target": "Parameter", "Name": "LipSync", "Ids": lip})
        m["Groups"] = groups

    out = f"{name}.model3.json"
    (dest / out).write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")

    dict_path = state / "model_dict.json"
    entries = json.loads(dict_path.read_text(encoding="utf-8"))
    entries = [e for e in entries if e.get("name") != name]
    entries.append(
        {
            "name": name,
            "description": spec.get("description", ""),
            "url": f"/live2d-models/{name}/{out}",
            "kScale": spec.get("kScale", 0.5),
            "initialXshift": spec.get("initialXshift", 0),
            "initialYshift": spec.get("initialYshift", 0),
            "kXOffset": 1150,
            "idleMotionGroupName": "Idle",
            "emotionMap": spec.get("emotionMap", {}),
            "tapMotions": {},
        }
    )
    dict_path.write_text(json.dumps(entries, ensure_ascii=False, indent=4), encoding="utf-8")
    print(f"[modèles] {name} installé ({len(exprs)} expressions).")
    return True


def set_default(state: Path, name: str) -> None:
    """Choisit le modèle dans conf.yaml (seule la ligne live2d_model_name change)."""
    conf = state / "conf.yaml"
    text = conf.read_text(encoding="utf-8")
    new, n = re.subn(
        r"^(\s*live2d_model_name:\s*)'[^']*'",
        lambda mt: f"{mt.group(1)}'{name}'",
        text,
        count=1,
        flags=re.M,
    )
    if n and new != text:
        conf.write_text(new, encoding="utf-8")
        print(f"[modèles] modèle par défaut : {name}")


def main() -> None:
    state, cfg_path = Path(sys.argv[1]), Path(sys.argv[2])
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    installed = {n for n, s in (cfg.get("models") or {}).items() if install(state, n, s)}
    default = cfg.get("default")
    if default:
        if default in installed or default == "mao_pro":
            set_default(state, default)
        else:
            print(f"[modèles] {default} non installé : modèle par défaut inchangé.", file=sys.stderr)


if __name__ == "__main__":
    main()
