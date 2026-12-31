#!/usr/bin/env python3
"""
Painel APS de demonstração — coleta de dados públicos por município (código IBGE).

Uso:
    python coletar.py 310620 --ano 2026
    python coletar.py 3106200 3118601 --ano 2026

Gera dados/{ibge6}/dados.json e atualiza dados/index.json.
Fontes: CNES (apidadosabertos), SIAPS público, Relatório APS e Fundo Nacional de Saúde.
Especificação: documento "Gerentivo – Consultoria IA (E-SUS e Claude)", 30/12/2026.

Regras principais (da especificação):
- dado ausente = null, nunca zero;
- se uma fonte falhar, registrar em metadados.fontes e manter o último dado válido;
- competência 202610 de cobertura APS e saúde bucal descartada (inconsistência na fonte);
- valores monetários somados em Decimal;
- nenhum dado pessoal real; telefones, e-mails e dados bancários não são publicados.
"""
import argparse
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import requests

SCHEMA_VERSAO = "1.0"
TZ = timezone(timedelta(hours=-3))
RAIZ = os.path.dirname(os.path.abspath(__file__))
DIR_DADOS = os.path.join(RAIZ, "dados")
DIR_CACHE_CNES = os.path.join(RAIZ, "cache_cnes")

CNES_API = "https://apidadosabertos.saude.gov.br/cnes/estabelecimentos"
SIAPS = "https://apisiaps.saude.gov.br"
RELAPS = "https://relatorioaps-prd.saude.gov.br"
FNS = "https://consultafns.saude.gov.br/recursos/consulta-detalhada"

# Competências descartadas por inconsistência na fonte, por conjunto do Relatório APS.
# Cobertura APS 202610 foi corrigida pela fonte em 30/12/2026 (conferência da E-SUS); saúde bucal 202610 segue zerada.
# Só remover depois de nova conferência da E-SUS.
DESCARTES_RELAPS = {"cobertura_aps": [], "saude_bucal": ["202610"]}

UF_POR_CODIGO = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA",
    "31": "MG", "32": "ES", "33": "RJ", "35": "SP",
    "41": "PR", "42": "SC", "43": "RS",
    "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}
REGIAO_POR_PRIMEIRO_DIGITO = {"1": "NORTE", "2": "NORDESTE", "3": "SUDESTE", "4": "SUL", "5": "CENTRO-OESTE"}

# Ordem de exibição e rótulos dos 7 indicadores de Qualidade (eSF/eAP).
INDICADORES_APS = [
    {"coTipoIndicador": 110, "codigo": "C1", "rotulo": "Mais Acesso"},
    {"coTipoIndicador": 108, "codigo": "C2", "rotulo": "Desenvolvimento Infantil"},
    {"coTipoIndicador": 107, "codigo": "C3", "rotulo": "Gestação e Puerpério"},
    {"coTipoIndicador": 105, "codigo": "C4", "rotulo": "Diabetes"},
    {"coTipoIndicador": 104, "codigo": "C5", "rotulo": "Hipertensão"},
    {"coTipoIndicador": 106, "codigo": "C6", "rotulo": "Pessoa Idosa"},
    {"coTipoIndicador": 109, "codigo": "C7", "rotulo": "Prevenção do Câncer"},
]

SESSAO = requests.Session()
SESSAO.headers.update({
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) painel-aps-gerentivo/1.0",
})


def agora_iso():
    return datetime.now(TZ).replace(microsecond=0).isoformat()


def log(msg):
    print(f"[{datetime.now(TZ):%H:%M:%S}] {msg}", flush=True)


class FonteErro(Exception):
    pass


def http(metodo, url, params=None, corpo=None, timeout=120, tentativas=3, headers=None):
    """GET/POST com 3 tentativas e espera progressiva em timeout, 429 ou 5xx."""
    ultimo = None
    for n in range(1, tentativas + 1):
        try:
            h = dict(headers or {})
            if corpo is not None:
                h["Content-Type"] = "application/json"
            r = SESSAO.request(metodo, url, params=params, json=corpo, timeout=timeout, headers=h)
            if r.status_code == 429 or r.status_code >= 500:
                ultimo = f"HTTP {r.status_code}"
            elif r.status_code >= 400:
                raise FonteErro(f"HTTP {r.status_code} em {url}")
            else:
                return r.json()
        except FonteErro:
            raise
        except (requests.RequestException, ValueError) as e:
            ultimo = f"{type(e).__name__}: {str(e)[:150]}"
        if n < tentativas:
            espera = 5 * n * n
            log(f"   tentativa {n} falhou ({ultimo}); nova tentativa em {espera}s")
            time.sleep(espera)
    raise FonteErro(f"{ultimo} em {url}")


def dec(v):
    """Converte número ou texto (inclusive com vírgula de milhar ou decimal) para Decimal; None se vazio."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    s = str(v).strip()
    try:
        return Decimal(s)
    except InvalidOperation:
        pass
    s2 = s.replace(".", "").replace(",", ".") if s.count(",") == 1 and "." in s else s.replace(",", "")
    try:
        return Decimal(s2)
    except InvalidOperation:
        return None


def num(v):
    d = dec(v)
    if d is None:
        return None
    return int(d) if d == d.to_integral_value() else float(d)


def reais(d):
    return None if d is None else float(d.quantize(Decimal("0.01")))


def comp_aaaamm(v):
    """Normaliza competência para AAAAMM. Aceita 'MM/AAAA', 'AAAAMM', 'AAAA-MM'."""
    if v is None:
        return None
    s = str(v).strip()
    if "/" in s:
        m, a = s.split("/")[:2]
        return f"{a.strip()[:4]}{int(m):02d}"
    if "-" in s:
        a, m = s.split("-")[:2]
        return f"{a}{int(m):02d}"
    return s[:6]


def sem_acento(v):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(v or "").upper().strip()) if unicodedata.category(c) != "Mn")


def ibge7_de(ibge6):
    """Dígito verificador do código IBGE de município (pesos 1,2,1,2,1,2; soma dos algarismos)."""
    soma = 0
    for i, ch in enumerate(ibge6):
        p = int(ch) * (1 if i % 2 == 0 else 2)
        soma += p // 10 + p % 10
    return ibge6 + str((10 - soma % 10) % 10)


def nova_fonte():
    return {"status": "pendente", "coletado_em": None, "urls": [], "avisos": []}


# ---------------------------------------------------------------- CNES

def coletar_cnes(ibge6, fonte):
    bruto = None
    url = f"{CNES_API}?codigo_municipio={ibge6}&codigo_tipo_unidade=2&status=1&limit=20&offset=..."
    fonte["urls"].append(url)
    try:
        bruto = []
        offset = 0
        while True:
            j = http("GET", CNES_API, params={"codigo_municipio": ibge6, "codigo_tipo_unidade": 2, "status": 1,
                                              "limit": 20, "offset": offset}, tentativas=2, timeout=60)
            pag = j.get("estabelecimentos") or []
            bruto.extend(pag)
            if len(pag) < 20:
                break
            offset += 20
            if offset > 5000:
                break
        fonte["status"] = "ok"
        fonte["coletado_em"] = agora_iso()
        # guarda cópia para quando a API não responder (ela recusa conexões de fora do Brasil)
        os.makedirs(DIR_CACHE_CNES, exist_ok=True)
        with open(os.path.join(DIR_CACHE_CNES, f"{ibge6}.json"), "w", encoding="utf-8") as f:
            json.dump({"ibge6": ibge6, "coletado_em": fonte["coletado_em"], "origem": CNES_API, "estabelecimentos": [
                {k: v for k, v in e.items() if "telefone" not in k and "email" not in k} for e in bruto]},
                f, ensure_ascii=False, indent=1)
    except FonteErro as e:
        caminho = os.path.join(DIR_CACHE_CNES, f"{ibge6}.json")
        if os.path.exists(caminho):
            with open(caminho, encoding="utf-8") as f:
                cache = json.load(f)
            bruto = cache["estabelecimentos"]
            fonte["status"] = "cache"
            fonte["coletado_em"] = cache.get("coletado_em")
            fonte["avisos"].append(f"API do CNES indisponível nesta execução ({e}); usada a cópia coletada em {cache.get('coletado_em')}.")
        else:
            fonte["status"] = "erro"
            fonte["avisos"].append(f"API do CNES indisponível e sem cópia salva: {e}")
            return None

    municipais = [e for e in bruto
                  if str(e.get("descricao_esfera_administrativa", "")).upper() == "MUNICIPAL"
                  and str(e.get("estabelecimento_faz_atendimento_ambulatorial_sus", "")).upper() == "SIM"]
    unidades = []
    for e in sorted(municipais, key=lambda x: str(x.get("nome_fantasia") or "")):
        lat = e.get("latitude_estabelecimento_decimo_grau")
        lon = e.get("longitude_estabelecimento_decimo_grau")
        unidades.append({
            "cnes": str(e.get("codigo_cnes")).zfill(7),
            "nome": e.get("nome_fantasia"),
            "logradouro": e.get("endereco_estabelecimento"),
            "numero": e.get("numero_estabelecimento"),
            "bairro": e.get("bairro_estabelecimento"),
            "cep": e.get("codigo_cep_estabelecimento"),
            "latitude": float(lat) if lat not in (None, "") else None,
            "longitude": float(lon) if lon not in (None, "") else None,
            "turno": e.get("descricao_turno_atendimento"),
            "data_atualizacao": e.get("data_atualizacao"),
        })
    sem_coord = sum(1 for u in unidades if u["latitude"] is None or u["longitude"] is None)
    if sem_coord:
        fonte["avisos"].append(f"{sem_coord} unidade(s) sem coordenadas: aparecem só na lista de endereços.")
    return {
        "criterio": "Tipo 2 (Centro de Saúde/Unidade Básica), ativo, esfera administrativa MUNICIPAL e atendimento ambulatorial SUS",
        "total_tipo2_ativos": len(bruto),
        "total_centros_saude": len(unidades),
        "unidades_sem_coordenadas": sem_coord,
        "unidades": unidades,
    }


# ---------------------------------------------------------------- SIAPS

def coletar_siaps(ibge6, uf, fonte, n_meses=12, n_quadrimestres=1):
    fonte["coletado_em"] = agora_iso()
    out = {"total_equipes": None, "equipes_por_tipo": None, "total_estabelecimentos": None,
           "classificacoes": ["Ótimo", "Bom", "Suficiente", "Regular"],
           "catalogo_indicadores": [], "competencia_mensal": None, "competencias_mensais": [],
           "distribuicao_mensal": {}, "evolucao_mensal": [], "comparativo": [],
           "quadrimestral": None, "nome_municipio": None}
    erros = 0

    def tenta(nome, f):
        nonlocal erros
        try:
            return f()
        except FonteErro as e:
            erros += 1
            fonte["avisos"].append(f"{nome}: {e}")
            log(f"   SIAPS {nome}: {e}")
            return None

    comps = tenta("competências", lambda: http("GET", f"{SIAPS}/api/public/filtros/competencias"))
    fonte["urls"].append(f"{SIAPS}/api/public/filtros/competencias")
    if not comps:
        fonte["status"] = "erro"
        return out
    mensais = sorted({c["nuCompetencia"] for c in comps if not c.get("quadrimestre")})
    quads = sorted({c["nuCompetencia"] for c in comps if c.get("quadrimestre")})

    muns = tenta("municípios da UF", lambda: http("GET", f"{SIAPS}/uf/{uf}/municipios"))
    if muns:
        for m in muns:
            if str(m.get("coMunicipioIbge")) == ibge6:
                out["nome_municipio"] = m.get("noMunicipio")

    componentes = tenta("componentes", lambda: http("GET", f"{SIAPS}/api/public/filtros/componentes"))
    fonte["urls"].append(f"{SIAPS}/api/public/filtros/componentes")
    catalogo = []
    if componentes:
        for comp in componentes:
            if str(comp.get("noComponente", "")).lower() != "qualidade":
                continue
            for eq in comp.get("equipesAvaliadas") or []:
                if eq.get("identificador") != "APS":
                    continue
                for ind in eq.get("indicadores") or []:
                    catalogo.append({"coTipoIndicador": ind.get("coTipoIndicador"), "codigo": ind.get("codigo"),
                                     "nome": ind.get("noIndicador"), "rotulo": ind.get("noLabelIndicador")})
    out["catalogo_indicadores"] = catalogo or [dict(i, nome=None) for i in INDICADORES_APS]

    eqs = tenta("equipes", lambda: http("GET", f"{SIAPS}/api/public/filtros/equipes",
                                        params={"municipioIbge": ibge6}, timeout=150))
    fonte["urls"].append(f"{SIAPS}/api/public/filtros/equipes?municipioIbge={ibge6}")
    if isinstance(eqs, list):
        out["total_equipes"] = len(eqs)
        tipos = {}
        for e in eqs:
            tipos[e.get("sgEquipe") or "?"] = tipos.get(e.get("sgEquipe") or "?", 0) + 1
        out["equipes_por_tipo"] = dict(sorted(tipos.items(), key=lambda x: -x[1]))

    ests = tenta("estabelecimentos", lambda: http("GET", f"{SIAPS}/api/public/filtros/estabelecimentos",
                                                  params={"municipioIbge": ibge6}, timeout=150))
    fonte["urls"].append(f"{SIAPS}/api/public/filtros/estabelecimentos?municipioIbge={ibge6}")
    if isinstance(ests, list):
        out["total_estabelecimentos"] = len(ests)

    # Monitoramento mensal: distribuição dos últimos n meses
    base = {"visualizacao": "MONITORAMENTO", "ufs": [uf], "municipios": [ibge6],
            "componente": "QUALIDADE", "tipoEquipe": "APS", "indicador": ""}
    fonte["urls"].append(f"{SIAPS}/api/public/paineis-analiticos/distribuicao-equipes (POST)")
    for comp in mensais[-n_meses:]:
        j = tenta(f"distribuição {comp}", lambda c=comp: http(
            "POST", f"{SIAPS}/api/public/paineis-analiticos/distribuicao-equipes", corpo=dict(base, competencia=c)))
        if not j or not j.get("linhas"):
            continue
        classes = j.get("classificacoes") or out["classificacoes"]
        linhas = []
        for ln in j["linhas"]:
            vals = [int(v) if v is not None else None for v in (ln.get("valores") or [])]
            # reordena para Ótimo/Bom/Suficiente/Regular pela posição na própria resposta
            mapa = dict(zip(classes, vals))
            vals_ord = [mapa.get(c) for c in out["classificacoes"]]
            total = sum(v for v in vals_ord if v is not None) if any(v is not None for v in vals_ord) else None
            linhas.append({"indicador": ln.get("indicador"), "valores": vals_ord, "total": total})
        out["distribuicao_mensal"][comp] = linhas
    meses_ok = sorted(out["distribuicao_mensal"])
    out["competencias_mensais"] = meses_ok
    out["competencia_mensal"] = meses_ok[-1] if meses_ok else None

    # Evolução montada a partir das distribuições mensais
    nomes = []
    for comp in meses_ok:
        for ln in out["distribuicao_mensal"][comp]:
            if ln["indicador"] not in nomes:
                nomes.append(ln["indicador"])
    for nome in nomes:
        pontos = []
        for comp in meses_ok:
            ln = next((x for x in out["distribuicao_mensal"][comp] if x["indicador"] == nome), None)
            if not ln:
                continue
            tot = ln["total"]
            pct = [round(v * 100 / tot, 1) if (tot and v is not None) else None for v in ln["valores"]]
            pontos.append({"periodo": comp, "valores": ln["valores"], "total": tot, "percentuais": pct})
        out["evolucao_mensal"].append({"indicador": nome, "pontos": pontos})

    # Comparativo: % de equipes Ótimo (Brasil, região, UF, município) por indicador
    if out["competencia_mensal"]:
        fonte["urls"].append(f"{SIAPS}/api/public/paineis-analiticos/equipes-otimas (POST)")
        for ind in INDICADORES_APS:
            corpo = {"visualizacao": "MONITORAMENTO", "ufs": [uf], "municipios": [ibge6], "componente": "QUALIDADE",
                     "tipoEquipe": "", "indicador": ind["codigo"], "competencia": out["competencia_mensal"],
                     "coTipoIndicador": ind["coTipoIndicador"]}
            j = tenta(f"equipes-ótimas {ind['codigo']}", lambda c=corpo: http(
                "POST", f"{SIAPS}/api/public/paineis-analiticos/equipes-otimas", corpo=c))
            if not j:
                continue
            linhas = [{"nivel": ln.get("nivel"), "unidade": ln.get("unidade"), "percentual": num(ln.get("percentual"))}
                      for ln in (j.get("linhas") or [])]
            out["comparativo"].append({"indicador": ind["codigo"], "coTipoIndicador": ind["coTipoIndicador"],
                                       "rotulo": ind["rotulo"], "competencia": out["competencia_mensal"],
                                       "linhas": linhas})

    # Avaliação quadrimestral (consulta estadual, filtrada localmente)
    quad_lista = []
    for q in quads[-n_quadrimestres:][::-1]:
        fonte["urls"].append(f"{SIAPS}/api/public/componente/indicador-quadrimestre/filtro (POST, UF {uf}, {q})")
        j = tenta(f"quadrimestre {q}", lambda qq=q: http(
            "POST", f"{SIAPS}/api/public/componente/indicador-quadrimestre/filtro",
            corpo={"uf": [uf], "nuQuadrimestre": [qq], "coMunicipioIbge": []}, timeout=180))
        if not j:
            continue

        def filtra(chave):
            return [x for x in (j.get(chave) or []) if str(x.get("coMunicipioIbge")) == ibge6]

        quad_lista.append({"competencia": q,
                           "classificacao_final": filtra("classificacaoFinalComponente"),
                           "por_indicador": filtra("conceitoPorIndicadorQualidade"),
                           "cvat": filtra("classificacaoFinalPorDimensaoCvat")})
    if quad_lista:
        out["quadrimestral"] = quad_lista[0]
        out["quadrimestrais"] = quad_lista
    out["competencias_quadrimestrais_disponiveis"] = quads

    fonte["status"] = "ok" if erros == 0 else ("parcial" if (meses_ok or out["total_equipes"]) else "erro")
    return out


# ---------------------------------------------------------------- Relatório APS

def coletar_relatorio_aps(ibge6, co_uf, ano, comp_inicio, comp_fim, fonte):
    fonte["coletado_em"] = agora_iso()
    p = {"unidadeGeografica": "MUNICIPIO", "coUf": co_uf, "coMunicipio": ibge6,
         "nuCompInicio": comp_inicio, "nuCompFim": comp_fim}
    descartes = []
    out = {"competencia_referencia": None, "aps": [], "saude_bucal": [], "acs": [], "regiao": None}
    erros = 0

    try:
        fonte["urls"].append(f"{RELAPS}/cobertura/aps")
        for r in http("GET", f"{RELAPS}/cobertura/aps", params=p) or []:
            c = comp_aaaamm(r.get("nuComp"))
            out["regiao"] = out["regiao"] or r.get("noRegiao")
            if c in DESCARTES_RELAPS["cobertura_aps"]:
                descartes.append({"fonte": "relatorio_aps", "conjunto": "cobertura_aps", "competencia": c,
                                  "motivo": "Inconsistência identificada na fonte",
                                  "valores_descartados": {"cobertura_pct": num(r.get("qtCobertura")), "esf": num(r.get("qtEsf"))}})
                continue
            out["aps"].append({"competencia": c, "populacao": num(r.get("qtPopulacao")), "cobertura_pct": num(r.get("qtCobertura")),
                               "esf": num(r.get("qtEsf")), "eap30": num(r.get("qtEap30")), "eap20": num(r.get("qtEap20")),
                               "esfr": num(r.get("qtEsfr")), "ecr": num(r.get("qtEcr")), "eapp20": num(r.get("qtEapp20")),
                               "eapp30": num(r.get("qtEapp30")), "capacidade_equipe": num(r.get("qtCapacidadeEquipe"))})
        out["aps"].sort(key=lambda x: x["competencia"])
        # Regra automática: número de eSF que quase dobra de um mês para o outro indica erro na fonte
        limpos = []
        for r in out["aps"]:
            ant = limpos[-1] if limpos else None
            if ant and ant["esf"] and r["esf"] is not None and r["esf"] >= 1.8 * ant["esf"] and r["esf"] - ant["esf"] >= 2:
                descartes.append({"fonte": "relatorio_aps", "conjunto": "cobertura_aps", "competencia": r["competencia"],
                                  "motivo": f"Variação brusca de eSF ({ant['esf']} para {r['esf']}) em relação a {ant['competencia']}",
                                  "valores_descartados": {"cobertura_pct": r["cobertura_pct"], "esf": r["esf"]}})
                continue
            limpos.append(r)
        out["aps"] = limpos
    except FonteErro as e:
        erros += 1
        fonte["avisos"].append(f"cobertura APS: {e}")

    try:
        fonte["urls"].append(f"{RELAPS}/cobertura/sb/v2")
        for r in http("GET", f"{RELAPS}/cobertura/sb/v2", params=p) or []:
            c = comp_aaaamm(r.get("nuCompetencia"))
            if c in DESCARTES_RELAPS["saude_bucal"]:
                descartes.append({"fonte": "relatorio_aps", "conjunto": "saude_bucal", "competencia": c,
                                  "motivo": "Inconsistência identificada na fonte"})
                continue
            e40, e30, e20 = num(r.get("qtEquipeSb40h")), num(r.get("qtEquipeSb30h")), num(r.get("qtEquipeSb20h"))
            out["saude_bucal"].append({"competencia": c, "esb40h": e40, "esb30h": e30, "esb20h": e20,
                                       "esb_total": None if None in (e40, e30, e20) else e40 + e30 + e20,
                                       "cobertura_sf_pct": num(r.get("pcCoberturaSbSf")),
                                       "cobertura_aps_pct": num(r.get("pcCoberturaSbAps")),
                                       "populacao": num(r.get("qtPopulacao"))})
        out["saude_bucal"].sort(key=lambda x: x["competencia"])
        # Regra automática: todas as eSB zeradas logo depois de um mês com equipes indica erro na fonte
        limpos = []
        for r in out["saude_bucal"]:
            ant = limpos[-1] if limpos else None
            if ant and ant["esb_total"] and r["esb_total"] == 0:
                descartes.append({"fonte": "relatorio_aps", "conjunto": "saude_bucal", "competencia": r["competencia"],
                                  "motivo": f"Equipes de saúde bucal zeradas (eram {ant['esb_total']} em {ant['competencia']})"})
                continue
            limpos.append(r)
        out["saude_bucal"] = limpos
    except FonteErro as e:
        erros += 1
        fonte["avisos"].append(f"saúde bucal: {e}")

    try:
        fonte["urls"].append(f"{RELAPS}/cobertura/acs")
        for r in http("GET", f"{RELAPS}/cobertura/acs", params=p) or []:
            out["acs"].append({"competencia": comp_aaaamm(r.get("nuComp")), "ativos": num(r.get("qtAcsAtivoAb")),
                               "cobertura": num(r.get("qtAcsCoberturaAb")), "cobertura_pct": num(r.get("pcCoberturaAcsAb"))})
        # a fonte pode repetir a mesma competência: fica a última linha de cada uma
        out["acs"] = sorted({a["competencia"]: a for a in out["acs"]}.values(), key=lambda x: x["competencia"])
    except FonteErro as e:
        erros += 1
        fonte["avisos"].append(f"ACS: {e}")

    if out["aps"]:
        out["competencia_referencia"] = out["aps"][-1]["competencia"]
        ref = out["competencia_referencia"]
        # ACS alinhado à competência de referência da cobertura APS
        out["acs_referencia"] = next((a for a in out["acs"] if a["competencia"] == ref), None)
        # saúde bucal: a competência mais recente válida até a referência (a da referência pode ter sido descartada)
        validas = [s for s in out["saude_bucal"] if s["competencia"] <= ref]
        out["saude_bucal_referencia"] = validas[-1] if validas else None

    # Financiamento por parcela
    fin = {"ano": ano, "total_ano": None, "parcelas": [], "fonte_total": "tipoRelatorio=AGRUPADO, soma de agrupamentos[].total"}
    pf = {"unidadeGeografica": "MUNICIPIO", "coUf": co_uf, "coMunicipio": ibge6,
          "nuParcelaInicio": f"{ano}01", "nuParcelaFim": f"{ano}12"}
    try:
        fonte["urls"].append(f"{RELAPS}/financiamento/pagamento?tipoRelatorio=AGRUPADO")
        j = http("GET", f"{RELAPS}/financiamento/pagamento", params=dict(pf, tipoRelatorio="AGRUPADO"), timeout=150)
        agr = (j or {}).get("agrupamentos") if isinstance(j, dict) else None
        if agr is None and isinstance(j, dict) and isinstance(j.get("data"), dict):
            agr = j["data"].get("agrupamentos")
        total = Decimal("0")
        for a in sorted(agr or [], key=lambda x: str(x.get("nuParcela"))):
            t = dec(a.get("total"))
            planos = []
            for pl in a.get("listaPagamentoPlanoOrcamentario") or []:
                planos.append({"descricao": pl.get("dsPlanoOrcamentario"), "gestao": pl.get("dsGestao"),
                               "custeio": reais(dec(pl.get("vlTotalCusteio"))),
                               "implantacao": reais(dec(pl.get("vlTotalImplantacao")))})
            fin["parcelas"].append({"parcela": str(a.get("nuParcela")), "competencia_cnes": str(a.get("nuCompCnes") or "") or None,
                                    "total": reais(t), "planos": planos})
            if t is not None:
                total += t
        fin["total_ano"] = reais(total) if fin["parcelas"] else None
        fin["data_referencia"] = j.get("data") if isinstance(j, dict) and not isinstance(j.get("data"), dict) else None
    except FonteErro as e:
        erros += 1
        fonte["avisos"].append(f"financiamento: {e}")
    out["financiamento"] = fin

    fonte["status"] = "ok" if erros == 0 else ("parcial" if out["aps"] else "erro")
    return out, descartes


# ---------------------------------------------------------------- FNS

def coletar_fns(ibge6, uf, ano, fonte):
    fonte["coletado_em"] = agora_iso()
    out = {"entidade": None, "manutencao_aps": None, "acoes": [], "pagamentos_mensais": [],
           "pagamentos_total_liquido": None, "diferenca_pagamentos_menos_acoes": None, "estruturacao_aps": None}
    erros = 0
    try:
        fonte["urls"].append(f"{FNS}/entidades")
        j = http("GET", f"{FNS}/entidades", params={"page": 1, "count": 50, "ano": ano, "tipoConsulta": 2,
                                                     "estado": uf, "municipio": ibge6})
        dados = ((j or {}).get("resultado") or {}).get("dados") or []
        cand = [d for d in dados if str(d.get("esferaAdministrativa", "")).upper() == "MUNICIPAL"
                and "MUNICIPAL" in str(d.get("razaoSocial", "")).upper() and "SAUDE" in str(d.get("razaoSocial", "")).upper().replace("Ú", "U")]
        if len(cand) != 1:
            cand2 = [d for d in dados if str(d.get("esferaAdministrativa", "")).upper() == "MUNICIPAL"]
            cand = cand if len(cand) == 1 else (cand2 if len(cand2) == 1 else [])
        if not cand:
            fonte["status"] = "pendente"
            fonte["avisos"].append("Fundo Municipal de Saúde não identificado de forma inequívoca; conferência manual necessária.")
            return out
        ent = cand[0]
        cnpj = str(ent.get("cpfCnpj"))
        out["entidade"] = {"nome": ent.get("razaoSocial"), "cnpj": cnpj}
    except FonteErro as e:
        fonte["status"] = "erro"
        fonte["avisos"].append(f"entidades: {e}")
        return out

    # Total anual por ação
    soma_acoes = None
    try:
        fonte["urls"].append(f"{FNS}/detalhe-acao")
        acoes = []
        totais_bloco = []
        page = 1
        while True:
            j = http("GET", f"{FNS}/detalhe-acao", params={"page": page, "count": 200, "ano": ano, "estado": uf,
                                                           "municipio": ibge6, "cpfCnpjUg": cnpj}, timeout=150)
            res = (j or {}).get("resultado") or {}
            dados = res.get("dados") or []
            acoes.extend(dados)
            for d in dados:
                totais_bloco.extend(d.get("totalBloco") or [])
            if page >= int(res.get("totalPaginas") or 1):
                break
            page += 1
        soma = Decimal("0")
        sel = []
        estrut = Decimal("0")
        for a in acoes:
            bp = a.get("blocoPacto") or {}
            ga = a.get("grupoAcao") or {}
            # grupo pelo nome: o id do grupo "ATENÇÃO PRIMÁRIA" muda conforme o bloco (12 na manutenção, 18 na estruturação)
            aps = sem_acento(ga.get("nome")) == "ATENCAO PRIMARIA"
            if str(bp.get("id")) == "11" and aps:
                estrut += dec(a.get("valorLiquido")) or Decimal("0")
            if str(bp.get("id")) == "10" and aps:
                vl = dec(a.get("valorLiquido")) or Decimal("0")
                soma += vl
                sel.append({"id": a.get("id"), "descricao": a.get("descricao"),
                            "componente": a.get("componenteBloco"),
                            "valor_total": reais(dec(a.get("valorTotal"))),
                            "valor_desconto": reais(dec(a.get("valorDescontoTotal"))),
                            "valor_liquido": reais(vl)})
        sel.sort(key=lambda x: -(x["valor_liquido"] or 0))
        out["acoes"] = sel
        soma_acoes = soma
        tot_desc = sum(((dec(x["valor_desconto"]) or Decimal("0")) for x in sel), Decimal("0"))
        tot_bruto = sum(((dec(x["valor_total"]) or Decimal("0")) for x in sel), Decimal("0"))
        out["manutencao_aps"] = {"valor_total": reais(tot_bruto), "valor_desconto": reais(tot_desc),
                                 "valor_liquido": reais(soma), "quantidade_acoes": len(sel)}
        out["estruturacao_aps"] = reais(estrut) if estrut else None
        # conferência com totalBloco (linha 1012: manutenção / atenção primária)
        conf = next((t for t in totais_bloco if str(t.get("id")) == "1012"), None)
        if conf is not None:
            vconf = dec(conf.get("valorLiquido"))
            out["manutencao_aps"]["conferencia_total_bloco"] = reais(vconf)
            if vconf is not None and abs(vconf - soma) > Decimal("0.01"):
                fonte["avisos"].append(f"Soma das ações ({reais(soma)}) difere do totalBloco 1012 ({reais(vconf)}).")
    except FonteErro as e:
        erros += 1
        fonte["avisos"].append(f"detalhe-acao: {e}")

    # Pagamentos mês a mês (mes=01..12)
    try:
        fonte["urls"].append(f"{FNS}/detalhe-pagamento (mes=01..12)")
        hoje = datetime.now(TZ)
        ultimo_mes = 12 if ano < hoje.year else hoje.month
        total_pag = Decimal("0")
        for mes in range(1, ultimo_mes + 1):
            regs = []
            page = 1
            while True:
                j = http("GET", f"{FNS}/detalhe-pagamento", params={"page": page, "count": 200, "ano": ano, "tipoConsulta": 2,
                                                                  "estado": uf, "municipio": ibge6, "cpfCnpjUg": cnpj,
                                                                  "mes": f"{mes:02d}"}, timeout=150)
                res = (j or {}).get("resultado") or {}
                regs.extend(res.get("dados") or [])
                if page >= int(res.get("totalPaginas") or 1):
                    break
                page += 1
            soma_mes = Decimal("0")
            n = 0
            for r in regs:
                if str(r.get("codigoBloco")) == "10" and sem_acento(r.get("nomeComponente")) == "ATENCAO PRIMARIA":
                    am = (str(r.get("anoPagamento")), str(r.get("mesPagamento")))
                    if am[0] and am[0] != str(ano):
                        continue
                    soma_mes += dec(r.get("valorLiquido")) or Decimal("0")
                    n += 1
            out["pagamentos_mensais"].append({"mes": f"{ano}{mes:02d}", "valor_liquido": reais(soma_mes) if n else None,
                                              "quantidade_registros": n})
            total_pag += soma_mes
        out["pagamentos_total_liquido"] = reais(total_pag)
        if soma_acoes is not None:
            dif = total_pag - soma_acoes
            out["diferenca_pagamentos_menos_acoes"] = reais(dif)
            if abs(dif) > Decimal("0.01"):
                fonte["avisos"].append(f"Pagamentos mensais somam {reais(total_pag)} e o detalhe por ação soma {reais(soma_acoes)} "
                                       f"(diferença {reais(dif)}). Total principal = detalhe por ação.")
    except FonteErro as e:
        erros += 1
        fonte["avisos"].append(f"detalhe-pagamento: {e}")

    fonte["status"] = "ok" if erros == 0 else ("parcial" if out["manutencao_aps"] else "erro")
    return out


# ---------------------------------------------------------------- Exemplos fictícios

def gerar_exemplos(ibge6, n_unidades):
    rnd = random.Random(int(ibge6))
    n_ubs = max(3, min(8, n_unidades or 5))
    letras = "ABCDEFGH"[:n_ubs]
    classes = ["Ótimo", "Bom", "Suficiente", "Regular"]
    linhas = ["Hipertensão", "Diabetes", "Gestação e Puerpério", "Desenvolvimento Infantil"]
    pend_por_linha = {
        "Hipertensão": ["Registro de pressão arterial", "Consulta no semestre"],
        "Diabetes": ["Hemoglobina glicada", "Exame dos pés", "Consulta no semestre"],
        "Gestação e Puerpério": ["Consulta de pré-natal", "Exames do 1º trimestre", "Consulta odontológica"],
        "Desenvolvimento Infantil": ["Vacinação em atraso", "Consulta de puericultura", "Peso e altura"],
    }
    ranking = []
    for i, l in enumerate(letras):
        for ind in linhas[:2]:
            ranking.append({"nome": f"UBS {l}", "equipe": f"Equipe Exemplo {l}", "indicador": ind,
                            "classificacao": rnd.choices(classes, weights=[2, 5, 4, 2])[0],
                            "pendencias": rnd.randint(3, 60)})
    busca = []
    k = 1
    for l in letras:
        for m in range(1, 3):
            for _ in range(rnd.randint(2, 5)):
                lc = rnd.choice(linhas)
                busca.append({"paciente": f"Paciente Fictício {k:03d}", "unidade": f"UBS {l}",
                              "equipe": f"Equipe Exemplo {l}", "microarea": f"Microárea Exemplo {(letras.index(l)) * 2 + m:02d}",
                              "acs": f"ACS Fictício {l}{m}", "linha_cuidado": lc,
                              "pendencia": rnd.choice(pend_por_linha[lc]), "dias_pendencia": rnd.randint(5, 150)})
                k += 1
    return {"ficticio": True, "aviso": "Dados de exemplo — requer acesso ao PEC",
            "ranking_unidades": ranking, "busca_ativa": busca}


# ---------------------------------------------------------------- Principal

def processar(ibge_in, ano, args):
    ibge_in = str(ibge_in).strip()
    if not ibge_in.isdigit() or len(ibge_in) not in (6, 7):
        raise SystemExit(f"Código IBGE inválido: {ibge_in}")
    ibge6 = ibge_in[:6]
    co_uf = ibge6[:2]
    uf = UF_POR_CODIGO.get(co_uf)
    if not uf:
        raise SystemExit(f"UF não reconhecida para {ibge_in}")
    log(f"== Município {ibge6} ({uf}) — ano {ano}")

    caminho = os.path.join(DIR_DADOS, ibge6, "dados.json")
    anterior = None
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as f:
            anterior = json.load(f)

    fontes = {k: nova_fonte() for k in ("cnes", "siaps", "relatorio_aps", "fns")}

    def seguro(chave, f, padrao):
        try:
            return f()
        except Exception as e:  # erro inesperado numa fonte não derruba as outras
            fontes[chave]["status"] = "erro"
            fontes[chave]["avisos"].append(f"erro inesperado: {type(e).__name__}: {e}")
            log(f"   ERRO inesperado em {chave}: {type(e).__name__}: {e}")
            return padrao

    log("CNES...")
    cnes = seguro("cnes", lambda: coletar_cnes(ibge6, fontes["cnes"]), None)
    log(f"   {fontes['cnes']['status']}: {cnes and cnes['total_centros_saude']} centros de saúde")

    log("SIAPS...")
    siaps = seguro("siaps", lambda: coletar_siaps(ibge6, uf, fontes["siaps"], n_meses=args.meses, n_quadrimestres=args.quadrimestres),
                   {"total_equipes": None, "competencia_mensal": None, "comparativo": [], "distribuicao_mensal": {},
                    "evolucao_mensal": [], "competencias_mensais": []})
    log(f"   {fontes['siaps']['status']}: equipes={siaps['total_equipes']} mensal={siaps['competencia_mensal']}")

    log("Relatório APS...")
    hoje = datetime.now(TZ)
    comp_fim = f"{hoje.year}{hoje.month:02d}"
    relaps, descartes = seguro("relatorio_aps", lambda: coletar_relatorio_aps(ibge6, co_uf, ano, args.inicio, comp_fim, fontes["relatorio_aps"]),
                               ({"competencia_referencia": None, "aps": [], "saude_bucal": [], "acs": [], "regiao": None,
                                 "financiamento": {"ano": ano, "total_ano": None, "parcelas": []}}, []))
    log(f"   {fontes['relatorio_aps']['status']}: referência={relaps['competencia_referencia']}")

    log("FNS...")
    fns = seguro("fns", lambda: coletar_fns(ibge6, uf, ano, fontes["fns"]),
                 {"entidade": None, "manutencao_aps": None, "acoes": [], "pagamentos_mensais": []})
    log(f"   {fontes['fns']['status']}: manutenção APS={fns['manutencao_aps'] and fns['manutencao_aps']['valor_liquido']}")

    # Consulta parcial do SIAPS: campo que falhou nesta execução fica com o último valor válido
    if anterior and fontes["siaps"]["status"] == "parcial":
        ant_s = anterior.get("siaps") or {}
        for campo in ("total_equipes", "equipes_por_tipo", "total_estabelecimentos"):
            if siaps.get(campo) is None and ant_s.get(campo) is not None:
                siaps[campo] = ant_s[campo]
                fontes["siaps"]["avisos"].append(f"{campo}: mantido o valor da coleta anterior ({anterior['metadados'].get('gerado_em')}).")

    # Fonte que falhou: manter o último dado válido com a data original
    if anterior:
        ant_f = (anterior.get("metadados") or {}).get("fontes") or {}
        if fontes["siaps"]["status"] == "erro" and anterior.get("siaps"):
            siaps = anterior["siaps"]
            fontes["siaps"]["avisos"].append(f"Mantido o último dado válido, coletado em {ant_f.get('siaps', {}).get('coletado_em')}.")
            fontes["siaps"]["status"] = "anterior"
            fontes["siaps"]["coletado_em"] = ant_f.get("siaps", {}).get("coletado_em")
        if fontes["relatorio_aps"]["status"] == "erro" and anterior.get("cobertura"):
            relaps = None
            fontes["relatorio_aps"]["status"] = "anterior"
            fontes["relatorio_aps"]["coletado_em"] = ant_f.get("relatorio_aps", {}).get("coletado_em")
        if fontes["fns"]["status"] == "erro" and (anterior.get("financiamento") or {}).get("fns"):
            fns = anterior["financiamento"]["fns"]
            fontes["fns"]["status"] = "anterior"
            fontes["fns"]["coletado_em"] = ant_f.get("fns", {}).get("coletado_em")

    nome = siaps.get("nome_municipio") or (anterior or {}).get("municipio", {}).get("nome")
    regiao = (relaps or {}).get("regiao") or REGIAO_POR_PRIMEIRO_DIGITO.get(co_uf[0])
    if relaps is None:
        cobertura = anterior["cobertura"]
        financ_rel = anterior["financiamento"].get("relatorio_aps")
    else:
        cobertura = {"competencia_referencia": relaps["competencia_referencia"], "aps": relaps["aps"],
                     "saude_bucal": relaps["saude_bucal"], "acs": relaps["acs"],
                     "acs_referencia": relaps.get("acs_referencia"), "saude_bucal_referencia": relaps.get("saude_bucal_referencia")}
        financ_rel = relaps["financiamento"]

    siaps.pop("nome_municipio", None)
    dados = {
        "schema_versao": SCHEMA_VERSAO,
        "municipio": {"ibge6": ibge6, "ibge7": ibge_in if len(ibge_in) == 7 else ibge7_de(ibge6), "nome": nome,
                      "uf": uf, "coUf": co_uf, "regiao": regiao},
        "metadados": {"gerado_em": agora_iso(), "fontes": fontes, "descartes": descartes,
                      "responsavel": "Gilmar Sousa — Gerentivo Tecnologia",
                      "aviso": "Painel de demonstração com dados públicos. Não é publicação oficial da prefeitura."},
        "cnes": cnes if cnes is not None else (anterior or {}).get("cnes"),
        "cobertura": cobertura,
        "siaps": siaps,
        "financiamento": {"ano": ano, "fns": fns, "relatorio_aps": financ_rel},
        "exemplos": gerar_exemplos(ibge6, (cnes or {}).get("total_centros_saude")),
    }
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
    log(f"   gravado {os.path.relpath(caminho, RAIZ)}")
    for k, f in fontes.items():
        log(f"   [{k}] {f['status']}" + "".join(f"\n      - {a.split(' em http')[0]}" for a in f["avisos"]))
    return dados


def atualizar_indice():
    os.makedirs(DIR_DADOS, exist_ok=True)
    lista = []
    if os.path.isdir(DIR_DADOS):
        for d in sorted(os.listdir(DIR_DADOS)):
            p = os.path.join(DIR_DADOS, d, "dados.json")
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    j = json.load(f)
                m = j["municipio"]
                lista.append({"ibge6": m["ibge6"], "nome": m.get("nome"), "uf": m.get("uf"),
                              "gerado_em": j["metadados"]["gerado_em"]})
    with open(os.path.join(DIR_DADOS, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"municipios": lista}, f, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser(description="Coleta dados públicos da APS por código IBGE")
    ap.add_argument("ibge", nargs="+", help="código IBGE de 6 ou 7 dígitos (um ou vários)")
    ap.add_argument("--ano", type=int, default=datetime.now(TZ).year, help="ano do financiamento (FNS e Relatório APS)")
    ap.add_argument("--inicio", default="202501", help="competência inicial da cobertura (AAAAMM)")
    ap.add_argument("--meses", type=int, default=12, help="meses do monitoramento SIAPS")
    ap.add_argument("--quadrimestres", type=int, default=1, help="quadrimestres da avaliação SIAPS")
    args = ap.parse_args()
    falhas = 0
    for cod in args.ibge:
        try:
            processar(cod, args.ano, args)
        except SystemExit:
            raise
        except Exception as e:  # um município com erro não derruba os outros
            falhas += 1
            log(f"ERRO no município {cod}: {type(e).__name__}: {e}")
    atualizar_indice()
    if falhas == len(args.ibge):
        sys.exit(1)


if __name__ == "__main__":
    main()
