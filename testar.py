#!/usr/bin/env python3
"""
Confere dados/310620/dados.json (Belo Horizonte) contra os valores de referência
registrados pela E-SUS em 30/12/2026. As competências ficam fixas, para que
novas competências não quebrem a conferência.

Uma diferença aqui não é necessariamente erro de código: a fonte pode ter mudado.
"""
import json
import os
import sys

ARQ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados", "310620", "dados.json")

resultados = []


def confere(nome, obtido, esperado, tol=0.0):
    if isinstance(esperado, (int, float)) and isinstance(obtido, (int, float)):
        ok = abs(obtido - esperado) <= tol
    else:
        ok = obtido == esperado
    resultados.append(ok)
    print(f"{'OK       ' if ok else 'DIFERENTE'} | {nome}: obtido={obtido!r} esperado={esperado!r}")


def main():
    if not os.path.exists(ARQ):
        print("Sem dados de BH para conferir.")
        return 0
    d = json.load(open(ARQ, encoding="utf-8"))
    print("Fontes:", {k: v["status"] for k, v in d["metadados"]["fontes"].items()})

    c = d.get("cnes") or {}
    confere("CNES tipo 2 ativos", c.get("total_tipo2_ativos"), 165)
    confere("CNES centros de saúde (filtro municipal)", c.get("total_centros_saude"), 154)
    confere("CNES unidades sem coordenadas", c.get("unidades_sem_coordenadas"), 0)

    s = d.get("siaps") or {}
    confere("SIAPS total de equipes", s.get("total_equipes"), 1066)
    confere("SIAPS equipes por tipo", s.get("equipes_por_tipo"), {"eSF": 648, "eSB": 318, "eMulti": 83, "eCR": 10, "eAPP": 7})
    confere("SIAPS estabelecimentos", s.get("total_estabelecimentos"), 156)
    ref_mensal = {
        "Prevenção do Câncer": [0, 6, 628, 5], "Diabetes": [32, 431, 174, 2], "Hipertensão": [150, 461, 26, 2],
        "Pessoa Idosa": [1, 540, 96, 2], "Gestação e Puerpério": [0, 6, 469, 164],
        "Desenvolvimento Infantil": [0, 1, 391, 247], "Mais Acesso": [161, 23, 7, 448],
    }
    dist = (s.get("distribuicao_mensal") or {}).get("202610") or []
    for ind, vals in ref_mensal.items():
        ln = next((x for x in dist if x["indicador"] == ind), None)
        confere(f"SIAPS 202610 {ind}", ln and ln["valores"], vals)
        confere(f"SIAPS 202610 {ind} total", ln and ln["total"], 639)
    comp = next((x for x in s.get("comparativo") or [] if x["indicador"] == "C1" and x["competencia"] == "202610"), None)
    if comp:
        niveis = {ln["nivel"]: ln["percentual"] for ln in comp["linhas"]}
        for nivel, v in {"BRASIL": 31.5, "REGIAO": 27.3, "ESTADO": 29.5, "MUNICIPIO": 25.2}.items():
            confere(f"SIAPS equipes ótimas C1 {nivel}", niveis.get(nivel), v, tol=0.05)
    else:
        confere("SIAPS comparativo C1 202610", None, "presente")
    q = next((x for x in s.get("quadrimestrais") or [] if x["competencia"] == "2026Q2"), None)
    if q:
        cf = next((x for x in q["classificacao_final"] if x.get("sgEquipe") == "eSF"
                   and str(x.get("tipoOrigem", "")).upper().startswith("QUAL")), None)
        if cf is None:
            cf = next((x for x in q["classificacao_final"] if x.get("sgEquipe") == "eSF"), None)
        confere("SIAPS 2026Q2 eSF Qualidade [Ó,B,S,R]",
                cf and [cf.get("qtdClassificacaoOtimo"), cf.get("qtdClassificacaoBom"),
                        cf.get("qtdClassificacaoSuficiente"), cf.get("qtdClassificacaoRegular")], [3, 549, 45, 0])
        has = next((x for x in q["por_indicador"] if x.get("sgEquipe") == "eSF" and x.get("coTipoIndicador") == 104), None)
        confere("SIAPS 2026Q2 eSF Hipertensão [Ó,B,S,R]",
                has and [has.get("qtdClassificacaoOtimo"), has.get("qtdClassificacaoBom"),
                         has.get("qtdClassificacaoSuficiente"), has.get("qtdClassificacaoRegular")], [96, 467, 34, 0])
    else:
        print("(quadrimestre 2026Q2 não coletado nesta execução)")

    cob = d.get("cobertura") or {}
    aps = {x["competencia"]: x for x in cob.get("aps") or []}
    a = aps.get("202609") or {}
    confere("Relatório APS 202609 cobertura %", a.get("cobertura_pct"), 92.41, tol=0.005)
    confere("Relatório APS 202609 eSF", a.get("esf"), 637)
    confere("Relatório APS 202609 população", a.get("populacao"), 2415872)
    a10 = aps.get("202610") or {}
    # a fonte corrigiu 202610 em 30/12 (92,43%) e voltou a ajustar em 31/12 (92,56%); conferir de novo se mudar
    confere("Relatório APS 202610 cobertura %", a10.get("cobertura_pct"), 92.56, tol=0.005)
    confere("Relatório APS 202610 eSF", a10.get("esf"), 638)
    confere("Saúde bucal 202610 descartada", "202610" in {x["competencia"] for x in cob.get("saude_bucal") or []}, False)
    sb = {x["competencia"]: x for x in cob.get("saude_bucal") or []}.get("202609") or {}
    confere("Saúde bucal 202609 total eSB", sb.get("esb_total"), 286)
    confere("Saúde bucal 202609 cobertura APS %", sb.get("cobertura_aps_pct"), 41.35, tol=0.005)
    acs = {x["competencia"]: x for x in cob.get("acs") or []}.get("202609") or {}
    confere("ACS 202609 ativos", acs.get("ativos"), 2393)
    confere("ACS 202609 cobertura %", acs.get("cobertura_pct"), 55.41, tol=0.005)

    fin = d.get("financiamento") or {}
    if fin.get("ano") == 2026:
        rel = fin.get("relatorio_aps") or {}
        confere("Relatório APS 2026 parcelas", len(rel.get("parcelas") or []), 12)
        p1 = next((p for p in rel.get("parcelas") or [] if p["parcela"] == "202601"), {})
        confere("Relatório APS parcela 202601", p1.get("total"), 30050022.42, tol=0.005)
        confere("Relatório APS soma 2026", rel.get("total_ano"), 347594676.42, tol=0.005)
        f = fin.get("fns") or {}
        confere("FNS CNPJ do Fundo Municipal", (f.get("entidade") or {}).get("cnpj"), "11728239000107")
        m = f.get("manutencao_aps") or {}
        confere("FNS manutenção APS (detalhe-acao)", m.get("valor_liquido"), 377085670.52, tol=0.005)
        confere("FNS quantidade de ações", m.get("quantidade_acoes"), 14)
        jan = next((p for p in f.get("pagamentos_mensais") or [] if p["mes"] == "202601"), {})
        confere("FNS pagamentos jan/2026", jan.get("valor_liquido"), 29252240.76, tol=0.005)
        confere("FNS pagamentos jan/2026 registros", jan.get("quantidade_registros"), 11)

    n_ok = sum(resultados)
    print(f"\nResultado: {n_ok}/{len(resultados)} conferências iguais à referência.")
    return 0 if n_ok == len(resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
