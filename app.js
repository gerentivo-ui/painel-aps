/* Painel APS — demonstração (Gerentivo). Lê somente dados/{ibge6}/dados.json. */
(function () {
  "use strict";

  const CLASSES = ["Ótimo", "Bom", "Suficiente", "Regular"];
  const CORES = { "Ótimo": "#15803D", "Bom": "#4ADE80", "Suficiente": "#F59E0B", "Regular": "#B91C1C" };
  const AZUL = "#1D4ED8", AZUL_CLARO = "#93C5FD", AZUL_NOITE = "#1E3A8A";
  const estreito = () => window.matchMedia("(max-width: 760px)").matches;
  const NIVEL_ROTULO = { BRASIL: "Brasil", REGIAO: "Região", ESTADO: "Estado", MUNICIPIO: "Município" };
  const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const SEM = '<div class="sem-dados">sem dados disponíveis</div>';

  const $ = (s) => document.querySelector(s);
  const graficos = {};
  let D = null;        // dados do município
  let mapa = null, camadaMapa = null;
  const estado = { periodo: "mensal", evol: "pct" };

  // ---------- formatação
  const nf = (v, casas = 0) => (v === null || v === undefined || Number.isNaN(v)) ? "—"
    : Number(v).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
  const pct = (v, casas = 1) => (v === null || v === undefined) ? "—" : nf(v, casas) + "%";
  const brl = (v) => (v === null || v === undefined) ? "—"
    : Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  const brlMi = (v) => (v === null || v === undefined) ? "—"
    : "R$ " + nf(v / 1e6, 1) + " mi";
  const comp = (c) => {
    if (!c) return "—";
    if (/Q\d$/.test(c)) return `${c.slice(-1)}º quadrimestre/${c.slice(0, 4)}`;
    return `${MESES[parseInt(c.slice(4, 6), 10) - 1]}/${c.slice(0, 4)}`;
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const dataBR = (iso) => iso ? new Date(iso).toLocaleDateString("pt-BR") : "—";

  function fonteTxt(chave, extra) {
    const f = (D.metadados.fontes || {})[chave] || {};
    const nomes = { cnes: "CNES (Ministério da Saúde)", siaps: "SIAPS — painéis públicos", relatorio_aps: "Relatório APS (Ministério da Saúde)", fns: "Fundo Nacional de Saúde — consulta detalhada" };
    let s = `Fonte: ${nomes[chave]}${extra ? " · " + extra : ""} · coletado em ${dataBR(f.coletado_em)}`;
    if (f.status === "cache") s = s.replace(/ · coletado em .*$/, ` · base do CNES consultada em ${dataBR(f.coletado_em)}`);
    if (f.status === "anterior") s += " (última atualização disponível)";
    if (f.status === "parcial") s += " · parte das consultas será refeita na próxima atualização";
    return s;
  }

  function grafico(id, cfg) {
    if (graficos[id]) graficos[id].destroy();
    const el = document.getElementById(id);
    if (!el) return;
    graficos[id] = new Chart(el, cfg);
  }

  function tabela(id, cab, linhas, numCols = []) {
    const el = document.getElementById(id);
    if (!linhas || !linhas.length) { el.innerHTML = `<tr><td>${SEM}</td></tr>`; return; }
    el.innerHTML = "<thead><tr>" + cab.map((c, i) => `<th class="${numCols.includes(i) ? "n" : ""}">${c}</th>`).join("") + "</tr></thead><tbody>" +
      linhas.map((l) => "<tr>" + l.map((c, i) => `<td class="${numCols.includes(i) ? "n" : ""}">${c}</td>`).join("") + "</tr>").join("") + "</tbody>";
  }

  // ---------- carga
  async function iniciar() {
    Chart.defaults.font.family = "Inter, system-ui, sans-serif";
    Chart.defaults.color = "#475569";
    Chart.defaults.borderColor = "#E2E8F0";
    let indice = { municipios: [] };
    try { indice = await (await fetch("dados/index.json", { cache: "no-cache" })).json(); } catch (e) { /* sem índice */ }
    const params = new URLSearchParams(location.search);
    let ibge = (params.get("ibge") || "").slice(0, 6);
    const sel = $("#sel-municipio");
    sel.innerHTML = indice.municipios.map((m) => `<option value="${m.ibge6}">${esc(m.nome ? nomeProprio(m.nome) : m.ibge6)} — ${m.uf}</option>`).join("");
    if (!ibge && indice.municipios.length) ibge = indice.municipios[0].ibge6;
    sel.value = ibge;
    sel.onchange = () => { location.search = "?ibge=" + sel.value; };
    if (!ibge) return erro("Nenhum município publicado ainda.");
    try {
      const r = await fetch(`dados/${ibge}/dados.json`, { cache: "no-cache" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      D = await r.json();
    } catch (e) {
      return erro(`Não foi possível carregar os dados do município ${esc(ibge)}.`);
    }
    montarCabecalho();
    document.querySelectorAll('a[href^="glossario.html"]').forEach((el) => {
      const [base, ancora] = el.getAttribute("href").split("#");
      el.href = `${base}?ibge=${D.municipio.ibge6}${ancora ? "#" + ancora : ""}`;
    });
    tela1(); tela2(); tela3(); tela5();
    ligarAbas();
    const aba = (location.hash || "").replace("#", "");
    if (["t1", "t2", "t3", "t4", "t5"].includes(aba)) mostrar(aba);
  }

  function erro(msg) {
    const e = $("#erro-carga"); e.hidden = false; e.innerHTML = msg;
    $("#titulo-municipio").textContent = "Painel APS";
  }

  function ligarAbas() {
    document.querySelectorAll("#abas button").forEach((b) => b.onclick = () => mostrar(b.dataset.tela));
  }
  function mostrar(id) {
    document.querySelectorAll("#abas button").forEach((b) => b.classList.toggle("ativa", b.dataset.tela === id));
    document.querySelectorAll(".tela").forEach((t) => t.hidden = t.id !== id);
    history.replaceState(null, "", location.search + "#" + id);
    if (id === "t4") tela4();
  }

  function montarCabecalho() {
    const m = D.municipio;
    const nome = m.nome ? nomeProprio(m.nome) : m.ibge6;
    $("#titulo-municipio").textContent = `${nome} / ${m.uf}`;
    document.title = `Painel APS — ${nome}/${m.uf} | Gerentivo`;
    const pop = lastAps()?.populacao;
    $("#sub-municipio").textContent = `IBGE ${m.ibge6} · Região ${titulo(m.regiao)}${pop ? " · população " + nf(pop) + " (Relatório APS)" : ""} · atualizado em ${dataBR(D.metadados.gerado_em)}`;
    $("#rodape-texto").textContent = `${D.metadados.aviso} Responsável: ${D.metadados.responsavel}.`;
    const CONJ = { cobertura_aps: "cobertura da APS", saude_bucal: "saúde bucal" };
    const desc = (D.metadados.descartes || []).map((d) => `${CONJ[d.conjunto] || d.conjunto} de ${comp(d.competencia)} (Relatório APS)`);
    $("#rodape-fontes").textContent = desc.length ? `Competências descartadas por inconsistência na fonte: ${desc.join(", ")}.` : "";
  }
  const titulo = (s) => s ? s.charAt(0) + s.slice(1).toLowerCase() : "—";
  const nomeProprio = (s) => !s ? "—" : s.toLowerCase().replace(/(^|[\s\-\/(])(\S)/g, (a, p, l) => p + l.toUpperCase())
    .replace(/ (De|Da|Do|Das|Dos|E|Em) /g, (a) => a.toLowerCase());
  const nomeCurto = (l) => {
    const n = nomeProprio(l.unidade);
    if (l.nivel === "ESTADO") return D.municipio.uf || n;
    if (l.nivel === "REGIAO") return n;
    return n.length > 16 ? n.slice(0, 15) + "…" : n;
  };
  const lastAps = () => { const a = D.cobertura?.aps || []; return a.length ? a[a.length - 1] : null; };

  // ---------- Tela 1
  function tela1() {
    const a = lastAps();
    const s = D.siaps || {};
    const fns = D.financiamento?.fns || {};
    const c = D.cnes || {};
    const ref = D.cobertura?.competencia_referencia;
    const eap = a ? (a.eap30 || 0) + (a.eap20 || 0) : null;
    const cartoes = [
      { rot: "Cobertura da APS", val: a ? pct(a.cobertura_pct, 2) : "—", det: a && a.cobertura_pct > 100
        ? `Acima de 100%: a capacidade das equipes (${nf(a.capacidade_equipe)} pessoas) supera a população (${nf(a.populacao)}) · ${comp(ref)}`
        : `Relatório APS · ${comp(ref)}` },
      { rot: "Equipes de Saúde da Família", val: a ? nf(a.esf) : "—", det: a ? `eSF · mais ${nf(eap)} eAP · ${comp(ref)}` : "Relatório APS" },
      { rot: "Centros de saúde", val: c.total_centros_saude != null ? nf(c.total_centros_saude) : "—", det: "CNES · unidades básicas municipais ativas" },
      { rot: "Equipes cadastradas no SIAPS", val: s.total_equipes != null ? nf(s.total_equipes) : "—", det: s.equipes_por_tipo ? Object.entries(s.equipes_por_tipo).map(([k, v]) => `${k} ${nf(v)}`).join(" · ") : "SIAPS" },
      { rot: `Repasses FNS — manutenção da APS ${D.financiamento?.ano || ""}`, val: fns.manutencao_aps ? brlMi(fns.manutencao_aps.valor_liquido) : "—", det: fns.manutencao_aps ? brl(fns.manutencao_aps.valor_liquido) + " líquido" : "FNS" },
    ];
    $("#cartoes").innerHTML = cartoes.map((k) => `<div class="cartao"><div class="rot">${esc(k.rot)}</div><div class="val">${k.val}</div><div class="det">${esc(k.det)}</div></div>`).join("");
    const avaliadas = firstTotal();
    $("#nota-totais").textContent = `O total do SIAPS reúne todos os tipos de equipe (eSF, eSB, eMulti, eCR, eAPP etc.). Os indicadores de qualidade mensais avaliam apenas eSF e eAP${avaliadas ? ` (${nf(avaliadas)} equipes avaliadas em ${comp(s.competencia_mensal)})` : ""}. O Relatório APS conta as equipes usadas no cálculo da cobertura.`;

    // Comparativo
    const comps = s.comparativo || [];
    const selc = $("#sel-comp-ind");
    selc.innerHTML = comps.map((x, i) => `<option value="${i}">${esc(x.rotulo || x.indicador)}</option>`).join("");
    const desenha = () => {
      const x = comps[selc.value];
      if (!x) { $("#g-comparativo").parentElement.innerHTML = SEM; return; }
      const ordem = ["BRASIL", "REGIAO", "ESTADO", "MUNICIPIO"];
      const linhas = ordem.map((n) => x.linhas.find((l) => l.nivel === n)).filter(Boolean);
      grafico("g-comparativo", {
        type: "bar",
        data: {
          labels: linhas.map((l) => estreito()
            ? [nomeCurto(l), pct(l.percentual)]
            : `${NIVEL_ROTULO[l.nivel]} — ${nomeProprio(l.unidade)}: ${pct(l.percentual)}`),
          datasets: [{ data: linhas.map((l) => l.percentual), backgroundColor: linhas.map((l) => l.nivel === "MUNICIPIO" ? AZUL : AZUL_CLARO), borderRadius: 6, maxBarThickness: 34 }],
        },
        options: { indexAxis: "y", maintainAspectRatio: false, layout: { padding: { left: 4, right: 8 } },
          plugins: { legend: { display: false }, tooltip: { callbacks: { title: (c) => `${NIVEL_ROTULO[linhas[c[0].dataIndex].nivel]} — ${nomeProprio(linhas[c[0].dataIndex].unidade)}`, label: (c) => pct(c.raw) } } },
          scales: { x: { beginAtZero: true, ticks: { callback: (v) => v + "%" } }, y: { ticks: { font: { size: estreito() ? 11 : 12 }, autoSkip: false } } } },
      });
      $("#fonte-comparativo").textContent = fonteTxt("siaps", `monitoramento ${comp(x.competencia)} · % de equipes classificadas como Ótimo`);
    };
    selc.onchange = desenha;
    desenha();

    // Saúde bucal
    const sb = D.cobertura?.saude_bucal_referencia;
    if (sb) {
      $("#resumo-bucal").innerHTML = `<div class="cartoes">
        <div class="cartao"><div class="rot">Cobertura de saúde bucal na APS</div><div class="val">${pct(sb.cobertura_aps_pct, 2)}</div><div class="det">${comp(sb.competencia)}</div></div>
        <div class="cartao"><div class="rot">Equipes de saúde bucal</div><div class="val">${nf(sb.esb_total)}</div><div class="det">40h: ${nf(sb.esb40h)} · 30h: ${nf(sb.esb30h)} · 20h: ${nf(sb.esb20h)}</div></div>
        ${D.cobertura?.acs_referencia ? `<div class="cartao"><div class="rot">Agentes comunitários de saúde</div><div class="val">${nf(D.cobertura.acs_referencia.ativos)}</div><div class="det">cobertura ACS ${pct(D.cobertura.acs_referencia.cobertura_pct, 2)} · ${comp(D.cobertura.acs_referencia.competencia)}</div></div>` : ""}
      </div>`;
    } else $("#resumo-bucal").innerHTML = SEM;
    $("#fonte-bucal").textContent = fonteTxt("relatorio_aps", "cobertura de saúde bucal e ACS");
  }
  function firstTotal() {
    const s = D.siaps || {};
    const d = (s.distribuicao_mensal || {})[s.competencia_mensal] || [];
    return d.length ? d[0].total : null;
  }

  // ---------- Tela 2
  function tela2() {
    const s = D.siaps || {};
    document.querySelectorAll("#alt-periodo button").forEach((b) => b.onclick = () => {
      estado.periodo = b.dataset.v;
      document.querySelectorAll("#alt-periodo button").forEach((x) => x.classList.toggle("ativa", x === b));
      preencheCompetencias(); desenhaPeriodo();
    });
    document.querySelectorAll("#alt-evol button").forEach((b) => b.onclick = () => {
      estado.evol = b.dataset.v;
      document.querySelectorAll("#alt-evol button").forEach((x) => x.classList.toggle("ativa", x === b));
      evolucao();
    });
    $("#sel-competencia").onchange = desenhaPeriodo;
    preencheCompetencias(); desenhaPeriodo();

    const ev = s.evolucao_mensal || [];
    $("#sel-evol-ind").innerHTML = ev.map((x, i) => `<option value="${i}">${esc(x.indicador)}</option>`).join("");
    $("#sel-evol-ind").onchange = evolucao;
    evolucao();
    prioridades();
  }
  function preencheCompetencias() {
    const s = D.siaps || {};
    const sel = $("#sel-competencia");
    const lista = estado.periodo === "mensal" ? (s.competencias_mensais || []).slice().reverse() : (s.quadrimestrais || []).map((q) => q.competencia);
    sel.innerHTML = lista.map((c) => `<option value="${c}">${comp(c)}</option>`).join("") || `<option>sem dados</option>`;
  }
  function desenhaPeriodo() {
    const mensal = estado.periodo === "mensal";
    $("#t2-mensal").hidden = !mensal; $("#t2-quad").hidden = mensal;
    mensal ? distribuicao() : quadrimestral();
  }
  function distribuicao() {
    const s = D.siaps || {};
    const c = $("#sel-competencia").value;
    const linhas = (s.distribuicao_mensal || {})[c] || [];
    if (!linhas.length) { tabela("tab-distribuicao", [], []); if (graficos["g-distribuicao"]) graficos["g-distribuicao"].destroy(); return; }
    const p = (l, i) => l.total ? (l.valores[i] ?? 0) * 100 / l.total : null;
    grafico("g-distribuicao", {
      type: "bar",
      data: { labels: linhas.map((l) => l.indicador), datasets: CLASSES.map((k, i) => ({ label: k, data: linhas.map((l) => p(l, i)), backgroundColor: CORES[k], _qtd: linhas.map((l) => l.valores[i]) })) },
      options: {
        indexAxis: "y", maintainAspectRatio: false,
        plugins: { tooltip: { callbacks: { label: (x) => `${x.dataset.label}: ${nf(x.dataset._qtd[x.dataIndex])} equipes (${pct(x.raw)})` } } },
        scales: { x: { stacked: true, max: 100, ticks: { callback: (v) => v + "%" } }, y: { stacked: true } },
      },
    });
    tabela("tab-distribuicao", ["Indicador", ...CLASSES.flatMap((k) => [k, "%"]), "Equipes avaliadas"],
      linhas.map((l) => [esc(l.indicador), ...CLASSES.flatMap((k, i) => [nf(l.valores[i]), l.total ? pct(p(l, i)) : "sem dados"]), nf(l.total)]),
      [1, 2, 3, 4, 5, 6, 7, 8, 9]);
    $("#fonte-distribuicao").textContent = fonteTxt("siaps", `monitoramento mensal ${comp(c)} · eSF e eAP · percentual = equipes na faixa ÷ soma das 4 faixas`);
  }
  function quadrimestral() {
    const s = D.siaps || {};
    const q = (s.quadrimestrais || []).find((x) => x.competencia === $("#sel-competencia").value) || s.quadrimestral;
    if (!q) { ["tab-quad-final", "tab-quad-ind", "tab-quad-cvat"].forEach((t) => tabela(t, [], [])); $("#sel-tipo-equipe").innerHTML = ""; return; }
    const tipos = [...new Set([...q.classificacao_final, ...q.por_indicador].map((x) => x.sgEquipe).filter(Boolean))];
    const sel = $("#sel-tipo-equipe");
    const atual = sel.value;
    sel.innerHTML = tipos.map((t) => `<option>${esc(t)}</option>`).join("");
    sel.value = tipos.includes(atual) ? atual : (tipos.includes("eSF") ? "eSF" : tipos[0]);
    sel.onchange = quadrimestral;
    const t = sel.value;
    const faixas = (x) => CLASSES.map((k) => { const ch = { "Ótimo": "Otimo", "Bom": "Bom", "Suficiente": "Suficiente", "Regular": "Regular" }[k]; return `${nf(x["qtdClassificacao" + ch])}${x["percentualClassificacao" + ch] != null ? ` <small>(${pct(x["percentualClassificacao" + ch])})</small>` : ""}`; });
    tabela("tab-quad-final", ["Componente", ...CLASSES, "Equipes válidas"],
      q.classificacao_final.filter((x) => x.sgEquipe === t).map((x) => [esc(/cvat/i.test(x.tipoOrigem || "") ? "CVAT (vínculo e acompanhamento territorial)" : titulo(x.tipoOrigem || "—")), ...faixas(x), nf(x.totalEquipesValidasParaComponente)]), [1, 2, 3, 4, 5]);
    tabela("tab-quad-ind", ["Indicador", ...CLASSES],
      q.por_indicador.filter((x) => x.sgEquipe === t).map((x) => [esc(x.noIndicador || x.coTipoIndicador), ...faixas(x)]), [1, 2, 3, 4]);
    tabela("tab-quad-cvat", ["Dimensão", ...CLASSES],
      q.cvat.filter((x) => x.sgEquipe === t).map((x) => [esc(x.noDimensao || x.coTipoIndicador), ...faixas(x)]), [1, 2, 3, 4]);
    $("#fonte-quad").textContent = fonteTxt("siaps", `avaliação quadrimestral ${comp(q.competencia)} · Qualidade e CVAT são componentes distintos e não são somados`);
  }
  function evolucao() {
    const s = D.siaps || {};
    const ev = (s.evolucao_mensal || [])[$("#sel-evol-ind").value];
    if (!ev || !ev.pontos.length) { $("#g-evolucao").parentElement.innerHTML = SEM; return; }
    const usarPct = estado.evol === "pct";
    grafico("g-evolucao", {
      type: "line",
      data: { labels: ev.pontos.map((p) => comp(p.periodo)), datasets: CLASSES.map((k, i) => ({ label: k, data: ev.pontos.map((p) => usarPct ? p.percentuais[i] : p.valores[i]), borderColor: CORES[k], backgroundColor: CORES[k], tension: .2, pointRadius: 3 })) },
      options: { maintainAspectRatio: false, plugins: { tooltip: { callbacks: { label: (x) => `${x.dataset.label}: ${usarPct ? pct(x.raw) : nf(x.raw) + " equipes"}` } } }, scales: { y: { beginAtZero: true, ticks: { callback: (v) => usarPct ? v + "%" : nf(v) } } } },
    });
    $("#fonte-evolucao").textContent = fonteTxt("siaps", `monitoramento mensal ${comp(ev.pontos[0].periodo)} a ${comp(ev.pontos[ev.pontos.length - 1].periodo)} · eSF e eAP`);
  }
  function prioridades() {
    const s = D.siaps || {};
    const linhas = ((s.distribuicao_mensal || {})[s.competencia_mensal] || []).filter((l) => l.total);
    const ord = linhas.map((l) => ({ ind: l.indicador, p: ((l.valores[2] || 0) + (l.valores[3] || 0)) * 100 / l.total, reg: (l.valores[3] || 0) * 100 / l.total, suf: (l.valores[2] || 0) * 100 / l.total }))
      .sort((a, b) => (b.reg - a.reg) || (b.suf - a.suf));
    $("#lista-prioridades").innerHTML = ord.length ? ord.map((x) => `<li><strong>${esc(x.ind)}</strong> — ${pct(x.reg)} das equipes em Regular · ${pct(x.suf)} em Suficiente<span class="barra" style="width:${Math.max(2, Math.round(x.reg * 1.6))}px"></span></li>`).join("") : `<li>${SEM}</li>`;
  }

  // ---------- Tela 3
  function tela3() {
    const fin = D.financiamento || {};
    const fns = fin.fns || {};
    const rel = fin.relatorio_aps || {};
    const m = fns.manutencao_aps;
    $("#cartoes-fin").innerHTML = [
      { rot: `FNS — manutenção da APS em ${fin.ano}`, val: m ? brl(m.valor_liquido) : "—", det: m ? `${nf(m.quantidade_acoes)} ações · desconto ${brl(m.valor_desconto)}` : "sem dados disponíveis" },
      { rot: "Fundo Municipal de Saúde", val: fns.entidade ? esc(nomeProprio(fns.entidade.nome).replace(/\bSaude\b/g, "Saúde")) : "—", det: fns.entidade ? `CNPJ ${fns.entidade.cnpj.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5")}` : "" },
      { rot: `Relatório APS — parcelas ${fin.ano}`, val: rel.total_ano != null ? brl(rel.total_ano) : "—", det: `${nf((rel.parcelas || []).length)} parcelas · fonte separada do FNS` },
    ].map((k) => `<div class="cartao"><div class="rot">${k.rot}</div><div class="val" style="font-size:1.25rem">${k.val}</div><div class="det">${k.det}</div></div>`).join("");

    // pagamentos mensais
    const pm = (fns.pagamentos_mensais || []);
    const dif = fns.diferenca_pagamentos_menos_acoes;
    if (dif != null && Math.abs(dif) > 0.01) {
      $("#aviso-pagamentos").innerHTML = `<p class="aviso">Atenção: a soma dos pagamentos mensais (${brl(fns.pagamentos_total_liquido)}) difere do total por ação (${brl(m && m.valor_liquido)}) em ${brl(dif)}. As duas consultas do FNS usam recortes diferentes; o total principal do painel é o detalhamento por ação. O gráfico mostra os pagamentos por mês do pagamento, sem ajustes.</p>`;
    } else $("#aviso-pagamentos").innerHTML = "";
    if (pm.some((p) => p.valor_liquido != null)) {
      grafico("g-pagamentos", {
        type: "bar",
        data: { labels: pm.map((p) => comp(p.mes)), datasets: [{ label: "Valor líquido", data: pm.map((p) => p.valor_liquido), backgroundColor: AZUL, borderRadius: 6 }] },
        options: { maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (x) => brl(x.raw) + ` · ${pm[x.dataIndex].quantidade_registros} registros` } } }, scales: { y: { ticks: { callback: (v) => "R$ " + nf(v / 1e6, 0) + " mi" } } } },
      });
    } else $("#caixa-g-pagamentos").innerHTML = SEM;
    $("#fonte-pagamentos").textContent = fonteTxt("fns", "detalhe de pagamentos, bloco Manutenção, componente Atenção Primária · agrupado pelo mês do pagamento");

    tabela("tab-acoes", ["Ação", "Valor total", "Desconto", "Valor líquido"],
      (fns.acoes || []).map((a) => [esc(a.descricao), brl(a.valor_total), brl(a.valor_desconto), brl(a.valor_liquido)]), [1, 2, 3]);
    $("#fonte-acoes").textContent = fonteTxt("fns", `detalhe por ação ${fin.ano} · bloco Manutenção das Ações e Serviços Públicos de Saúde, grupo Atenção Primária${fns.estruturacao_aps ? ` · estruturação da APS (${brl(fns.estruturacao_aps)}) não incluída` : ""}`);

    const parc = rel.parcelas || [];
    if (parc.length) {
      grafico("g-parcelas", {
        type: "bar",
        data: { labels: parc.map((p) => "Parcela " + comp(p.parcela)), datasets: [{ data: parc.map((p) => p.total), backgroundColor: AZUL_NOITE, borderRadius: 6 }] },
        options: { maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (x) => brl(x.raw) } } }, scales: { y: { ticks: { callback: (v) => "R$ " + nf(v / 1e6, 0) + " mi" } } } },
      });
    } else $("#g-parcelas").parentElement.innerHTML = SEM;
    const planos = {};
    parc.forEach((p) => (p.planos || []).forEach((pl) => {
      const k = pl.descricao || "—";
      planos[k] = planos[k] || { custeio: 0, implantacao: 0 };
      planos[k].custeio += pl.custeio || 0; planos[k].implantacao += pl.implantacao || 0;
    }));
    tabela("tab-planos", ["Plano orçamentário (soma das parcelas)", "Custeio", "Implantação"],
      Object.entries(planos).sort((a, b) => b[1].custeio - a[1].custeio).map(([k, v]) => [esc(k), brl(v.custeio), brl(v.implantacao)]), [1, 2]);
    $("#fonte-parcelas").textContent = fonteTxt("relatorio_aps", `financiamento por parcela ${fin.ano}`);
  }

  // Unidade cuja vizinha mais próxima está muito longe (provável erro de coordenada no cadastro)
  function outliers(lista) {
    const fora = new Set();
    if (lista.length < 4) return fora;
    const r = Math.PI / 180;
    const km = (a, b) => { const dl = (b.latitude - a.latitude) * r, dn = (b.longitude - a.longitude) * r;
      const h = Math.sin(dl / 2) ** 2 + Math.cos(a.latitude * r) * Math.cos(b.latitude * r) * Math.sin(dn / 2) ** 2; return 2 * 6371 * Math.asin(Math.sqrt(h)); };
    const vizinho = lista.map((u, i) => Math.min(...lista.map((v, k) => k === i ? Infinity : km(u, v))));
    const ord = vizinho.slice().sort((a, b) => a - b), mediana = ord[ord.length >> 1];
    const limite = Math.max(5, mediana * 5);
    lista.forEach((u, i) => { if (vizinho[i] > limite) fora.add(u.cnes); });
    return fora;
  }

  // ---------- Tela 4
  function tela4() {
    const c = D.cnes || {};
    const us = c.unidades || [];
    $("#contagem-mapa").textContent = us.length ? `${nf(us.length)} centros de saúde${c.unidades_sem_coordenadas ? ` · ${nf(c.unidades_sem_coordenadas)} sem coordenadas (só na lista)` : ""}` : "";
    $("#fonte-mapa").textContent = fonteTxt("cnes", c.criterio ? `critério: ${c.criterio}` : "");
    const comCoord = us.filter((u) => u.latitude != null && u.longitude != null);
    const foraDoPadrao = outliers(comCoord);
    $("#aviso-coord").innerHTML = foraDoPadrao.size
      ? `<p class="aviso" style="margin-bottom:.7rem">${foraDoPadrao.size === 1 ? "1 unidade tem" : foraDoPadrao.size + " unidades têm"} coordenada no CNES muito distante de todas as outras unidades (marcador vermelho), o que indica provável erro de cadastro na fonte. O mapa abre enquadrando as demais; a unidade continua na lista, com o aviso “coordenada divergente no CNES”.</p>`
      : "";
    if (!mapa && us.length) {
      mapa = L.map("mapa", { scrollWheelZoom: false });
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, attribution: "© OpenStreetMap" }).addTo(mapa);
      camadaMapa = L.featureGroup().addTo(mapa);
      const limites = [];
      comCoord.forEach((u) => {
        const fora = foraDoPadrao.has(u.cnes);
        const cor = fora ? "#B91C1C" : AZUL;
        L.circleMarker([u.latitude, u.longitude], { radius: 7, color: "#FFFFFF", weight: 1.5, fillColor: cor, fillOpacity: .9 })
          .bindPopup(`<strong>${esc(u.nome)}</strong><br>CNES ${esc(u.cnes)}<br>${esc(u.logradouro)}, ${esc(u.numero)} — ${esc(u.bairro)}<br><small>${esc(u.turno)}</small>${fora ? '<br><span class="alerta-coord">Coordenada divergente no CNES</span>' : ""}`)
          .addTo(camadaMapa);
        if (!fora) limites.push([u.latitude, u.longitude]);
      });
      if (limites.length === 1) mapa.setView(limites[0], 14);
      else if (limites.length) mapa.fitBounds(L.latLngBounds(limites).pad(0.08));
    } else if (!us.length) $("#mapa").innerHTML = SEM;
    setTimeout(() => mapa && mapa.invalidateSize(), 50);

    const lista = (filtro) => {
      const f = (filtro || "").toLowerCase();
      tabela("tab-unidades", ["Unidade", "CNES", "Endereço", "Bairro", "Turno"],
        us.filter((u) => !f || [u.nome, u.bairro, u.cnes].join(" ").toLowerCase().includes(f))
          .map((u) => [esc(u.nome), esc(u.cnes), `${esc(u.logradouro)}, ${esc(u.numero)}${u.latitude == null ? " <small>(sem coordenada)</small>" : ""}${foraDoPadrao.has(u.cnes) ? ' <span class="alerta-coord">· coordenada divergente no CNES</span>' : ""}`, esc(u.bairro), esc(u.turno)]));
    };
    $("#busca-unidade").oninput = (e) => lista(e.target.value);
    lista("");

    const ordemClasse = { "Ótimo": 0, "Bom": 1, "Suficiente": 2, "Regular": 3 };
    const rk = ((D.exemplos || {}).ranking_unidades || []).slice()
      .sort((a, b) => (ordemClasse[a.classificacao] - ordemClasse[b.classificacao]) || (a.pendencias - b.pendencias) || a.nome.localeCompare(b.nome));
    tabela("tab-ranking", ["#", "Unidade (fictícia)", "Equipe (fictícia)", "Indicador", "Classificação", "Pendências"],
      rk.map((r, i) => [i + 1, esc(r.nome), esc(r.equipe), esc(r.indicador), `<span class="etq ${esc(r.classificacao)}">${esc(r.classificacao)}</span>`, nf(r.pendencias)]), [0, 5]);
  }

  // ---------- Tela 5
  function tela5() {
    const ba = (D.exemplos || {}).busca_ativa || [];
    const filtros = { "f-equipe": "equipe", "f-micro": "microarea", "f-acs": "acs", "f-linha": "linha_cuidado" };
    Object.entries(filtros).forEach(([id, campo]) => {
      const vals = [...new Set(ba.map((x) => x[campo]))].sort();
      $("#" + id).innerHTML = `<option value="">Todas</option>` + vals.map((v) => `<option>${esc(v)}</option>`).join("");
      $("#" + id).onchange = aplica;
    });
    function aplica() {
      const f = Object.fromEntries(Object.entries(filtros).map(([id, campo]) => [campo, $("#" + id).value]));
      const sel = ba.filter((x) => Object.entries(f).every(([k, v]) => !v || x[k] === v)).sort((a, b) => b.dias_pendencia - a.dias_pendencia);
      tabela("tab-busca", ["Paciente (fictício)", "Linha de cuidado", "Pendência", "Dias", "Equipe", "Microárea", "ACS"],
        sel.map((x) => [esc(x.paciente), esc(x.linha_cuidado), esc(x.pendencia), nf(x.dias_pendencia), esc(x.equipe), esc(x.microarea), esc(x.acs)]), [3]);
      const cont = {};
      sel.forEach((x) => cont[x.microarea] = (cont[x.microarea] || 0) + 1);
      tabela("tab-micro", ["Microárea", "Pendências"], Object.entries(cont).sort().map(([k, v]) => [esc(k), nf(v)]), [1]);
    }
    aplica();
  }

  iniciar();
})();
