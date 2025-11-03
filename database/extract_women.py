import json, re, csv, sys, collections
from pathlib import Path

# ===== CONFIG =====
INPUT = Path("dicionario_biografico.json")  # ajuste se necessário
SAIDA_TODOS = Path("todas_entradas_classificadas.csv")
SAIDA_MULHERES = Path("entradas_mulheres_provaveis.csv")

USAR_CAMPO_GENDER_EXISTENTE = True  # se o JSON já traz "gender": "f"/"m", respeitar?
ACEITAR_F_SEM_DESC = True          # se gender == 'f' mesmo sem pistas textuais

# nomes tipicamente femininos (PT/IT/ES) – acrescente o que encontrar no corpus
FEMALE_NAMES = {
    "anita","anna","maria","teresa","elisa","elisabetta","giuseppina","carla","carolina",
    "angelica","angela","amelia","amelinda","virginia","lucia","giulia","sofia","isabella",
    "giovanna","francesca","caterina","beatrice","chiara","bianca","maddalena","paola",
    "laura","filomena","rosalia","rita","adelaide","antonietta","eleonora","emilia",
    "paulina","camila","lidia"
}

# pistas lexicais femininas frequentes nos verbetes (minúsculas, sem acento opcional)
FEMALE_CUES = [
    r"\b(donna|signora|madre|figlia|moglie|vedov[ae]?|suocera|contessa|principessa)\b",
    r"\b(esposa|mãe|filha|viúv[ao]?)\b",
    r"\b(vivandiera|maestra|patriota\b.*?\b(lei|ella))",
    r"\b(attrice|pittrice|poetessa|studentessa)\b",
]
MALE_CUES = [
    r"\b(uomo|signor|padre|figlio|marito)\b",
    r"\b(padre|filho|esposo)\b",
    r"\b(attore|pittore|poeta|studente)\b",
]

# exceções de nomes masculinos em -a
MASC_EXCEPTIONS = {"andrea","luca","ezra","joshua","elija","misha","josé a. andrea"}

# correções manuais (sobrenome, prenome, ou chave inteira do verbete) → 'f' ou 'm'
# Ex.: {"ALDISIO SAMMITO": "f"} marcará como feminino qualquer chave que contenha
MANUAL_FIX = {
    # "SOBRENOME, NOME": "f",
}

# ===== FUNÇÕES =====
def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()

def lower_no_accents(s: str) -> str:
    t = s.lower()
    t = (t.replace("á","a").replace("à","a").replace("â","a").replace("ã","a")
           .replace("é","e").replace("ê","e").replace("è","e")
           .replace("í","i").replace("ì","i").replace("î","i")
           .replace("ó","o").replace("ô","o").replace("õ","o").replace("ò","o")
           .replace("ú","u").replace("ù","u").replace("û","u")
           .replace("ç","c"))
    return t

def guess_from_key(entry_key: str):
    # chave costuma ser "SOBRENOME, PRENOME(S)"
    parts = [p.strip() for p in entry_key.split(",")]
    given = parts[1] if len(parts) > 1 else parts[0]
    toks = re.split(r"[ \-\'\(\)\/]+", given)
    toks_norm = [lower_no_accents(t) for t in toks if t]
    # prenome feminino explícito
    if any(t in FEMALE_NAMES for t in toks_norm):
        return ("female-name", 2)
    # heurística de final -a
    if any(len(t) >= 3 and t.endswith("a") and t not in MASC_EXCEPTIONS for t in toks_norm):
        return ("female-a-ending", 1)
    return (None, 0)

def guess_from_desc(desc_list):
    joined = " ".join(desc_list or [])
    lj = lower_no_accents(joined)
    for pat in FEMALE_CUES:
        if re.search(pat, lj):
            return ("female-cue", 3)
    for pat in MALE_CUES:
        if re.search(pat, lj):
            return ("male-cue", -3)
    return (None, 0)

def apply_manual_fix(entry_key: str):
    k = entry_key.upper()
    for frag, g in MANUAL_FIX.items():
        if frag.upper() in k:
            return g
    return None

def classify(entry_key, obj):
    # 1) correção manual
    mf = apply_manual_fix(entry_key)
    if mf in {"f","m"}:
        return mf, "manual-fix", 10

    # 2) usar gender já existente
    g_exist = (obj.get("gender") or "").strip().lower()
    if USAR_CAMPO_GENDER_EXISTENTE and g_exist in {"f","m"}:
        # se 'f' e aceitamos sem pista textual, retornar já
        if g_exist == "f" and ACEITAR_F_SEM_DESC:
            return "f", "field-gender", 9
        # caso contrário, seguimos com score mas damos um bônus
        bonus = 2 if g_exist == "f" else -2
    else:
        bonus = 0

    # 3) heurísticas
    name_sig, name_score = guess_from_key(entry_key)
    desc_sig, desc_score = guess_from_desc(obj.get("descriptions", []))
    score = bonus + name_score + desc_score

    # 4) decisão final
    if score >= 2:
        return "f", f"{name_sig or ''}|{desc_sig or ''}".strip("|"), score
    if score <= -2:
        return "m", f"{name_sig or ''}|{desc_sig or ''}".strip("|"), score
    return "u", f"{name_sig or ''}|{desc_sig or ''}".strip("|"), score

def main():
    if not INPUT.exists():
        print(f"Arquivo não encontrado: {INPUT.resolve()}")
        sys.exit(1)

    data = json.loads(INPUT.read_text(encoding="utf-8"))
    rows = []
    for key, obj in data.items():
        g, signal, score = classify(key, obj)
        descs = obj.get("descriptions") or []
        row = {
            "entry_key": key,
            "id": obj.get("id",""),
            "gender_class": g,            # f | m | u (unknown)
            "signals": signal,
            "score": score,
            "has_field_gender": bool(obj.get("gender")),
            "field_gender": (obj.get("gender") or "").lower(),
            "sample_desc": norm(descs[0]) if descs else "",
            "volumes": ";".join(str(o.get("volume")) for o in obj.get("occurrences", [])),
            "pages": ";".join(",".join(str(p) for p in o.get("pages", [])) for o in obj.get("occurrences", [])),
        }
        rows.append(row)

    # salvar CSV geral
    with SAIDA_TODOS.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # salvar apenas prováveis mulheres
    mulheres = [r for r in rows if r["gender_class"] == "f"]
    with SAIDA_MULHERES.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(mulheres)

    # resumo no stdout
    cnt = collections.Counter(r["gender_class"] for r in rows)
    total = len(rows)
    print("Resumo:")
    print(f"  total: {total}")
    print(f"  femininas: {cnt.get('f',0)} ({cnt.get('f',0)/total:.1%})")
    print(f"  masculinas: {cnt.get('m',0)} ({cnt.get('m',0)/total:.1%})")
    print(f"  indefinidas: {cnt.get('u',0)} ({cnt.get('u',0)/total:.1%})")
    print()
    print("Arquivos gerados:")
    print(f"  - {SAIDA_TODOS}")
    print(f"  - {SAIDA_MULHERES}")

if __name__ == "__main__":
    main()