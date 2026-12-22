import json, datetime, os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "_data")

with open(os.path.join(DATA, "realizado.json")) as f:
    REALIZADO_ROWS = json.load(f)          # [[du,verde,azul,amarelo], ...]
with open(os.path.join(DATA, "existente.json")) as f:
    EXISTENTE_ROWS = json.load(f)          # [[vencimento_iso_str, "AZUL"|"VERDE", valor], ...]
with open(os.path.join(DATA, "producao.json")) as f:
    PROD_ROWS_RAW = json.load(f)           # [[segmento,bucket,balde,valor], ...]
with open(os.path.join(DATA, "amarelo.json")) as f:
    AMARELO_MAP_RAW = json.load(f)         # {"dow": media}  (dow as string key in JSON)
with open(os.path.join(DATA, "metas.json")) as f:
    METAS = json.load(f)                   # {"verde":X,"azul":Y,"amarelo":Z}

PROD_ROWS = {(r[0], r[1], r[2]): r[3] for r in PROD_ROWS_RAW}
AMARELO_MAP = {int(k): v for k, v in AMARELO_MAP_RAW.items()}

HOJE = datetime.date.today()

FERIADOS = {"2026-09-07","2026-10-12","2026-11-02","2026-11-20","2026-12-24","2026-12-25","2026-12-31",
            "2027-01-01","2027-02-08","2027-02-09","2027-03-26","2027-04-21","2027-05-27",
            "2027-09-07","2027-10-12","2027-11-02","2027-11-15","2027-12-24","2027-12-31"}

def eh_du(d):
    iso = d.isoformat()
    if iso in FERIADOS: return False
    return d.weekday() < 5

def proximo_du(d):
    while not eh_du(d):
        d = d + datetime.timedelta(days=1)
    return d

def listar_dus_do_mes(hoje):
    y,m = hoje.year, hoje.month
    if m==12: dias_no_mes = 31
    else: dias_no_mes = (datetime.date(y, m+1,1)-datetime.timedelta(days=1)).day
    lista=[]
    for dia in range(1,dias_no_mes+1):
        d = datetime.date(y,m,dia)
        if eh_du(d): lista.append(d)
    return lista

TAXAS = {
 "INTERNA":{"P1_D0":0.495,"P1_1_3":0.304,"P1_4_7":0.205,"P1_8_15":0.172,"P1_16p":0.234},
 "ESCRITORIOS":{"P1_D0":0.609,"P1_1_3":0.472,"P1_4_7":0.331,"P1_8_15":0.400,"P1_16p":0.112},
 "BOT":{"P1_D0":0.116,"P1_1_3":0.116,"P1_4_7":0.116,"P1_8_15":0.116,"P1_16p":0.116},
}
GAP_BUCKET = {"P1_D0":0,"P1_1_3":2,"P1_4_7":6,"P1_8_15":12,"P1_16p":20}

lista = listar_dus_do_mes(HOJE)
TOTAL = len(lista)
limite_real = 0
for i,d in enumerate(lista):
    if d < HOJE: limite_real = i+1
hoje_eh_du = eh_du(HOJE)

realizado = {}
for row in REALIZADO_ROWS:
    du,v,a,am = row
    realizado[du] = (v or 0, a or 0, am or 0)

existente_map = {}
for venc, balde, v in EXISTENTE_ROWS:
    d = datetime.date.fromisoformat(str(venc)[:10])
    if not eh_du(d): d = proximo_du(d)
    key = d.isoformat()
    existente_map.setdefault(key, {"VERDE":0,"AZUL":0})
    existente_map[key][balde] += v

amarelo_media = sum(AMARELO_MAP.values())/len(AMARELO_MAP) if AMARELO_MAP else 0

def producao_futura(data_iso):
    verde=azul=0
    d = datetime.date.fromisoformat(data_iso)
    for seg in ["BOT","ESCRITORIOS","INTERNA"]:
        for bucket,gap in GAP_BUCKET.items():
            data_prod = d - datetime.timedelta(days=gap)
            if data_prod < HOJE: continue
            taxa = TAXAS.get(seg,{}).get(bucket)
            if taxa is None: continue
            vA = PROD_ROWS.get((seg,bucket,"AZUL"))
            vV = PROD_ROWS.get((seg,bucket,"VERDE"))
            if vA: azul += vA*taxa
            if vV: verde += vV*taxa
    return verde,azul

def sql_dow(d):
    return (d.weekday()+1)%7 + 1

DIAS=[]
cum_v=cum_a=cum_am=0
idx_hoje_du = limite_real if hoje_eh_du else max(limite_real-1,0)
for du in range(1,TOTAL+1):
    if du<=limite_real:
        v,a,am = realizado.get(du,(0,0,0))
        tipo='R'
    else:
        data_iso = lista[du-1].isoformat()
        ex = existente_map.get(data_iso, {"VERDE":0,"AZUL":0})
        pv,pa = producao_futura(data_iso)
        v = ex["VERDE"]+pv; a = ex["AZUL"]+pa
        dow = sql_dow(lista[du-1])
        am = AMARELO_MAP.get(dow, amarelo_media)
        tipo = 'H' if (du==idx_hoje_du+1 and hoje_eh_du) else 'P'
        if tipo=='H':
            real = realizado.get(du)
            if real:
                v = real[0]+v; a = real[1]+a; am = max(am, real[2])
    cum_v+=v; cum_a+=a; cum_am+=am
    DIAS.append({"tipo":tipo,"verde":round(v,2),"azul":round(a,2),"amarelo":round(am,2),
                 "cum_verde":round(cum_v,2),"cum_azul":round(cum_a,2),"cum_amarelo":round(cum_am,2),
                 "cum_total":round(cum_v+cum_a+cum_am,2)})

HOJE_DU_INDEX = idx_hoje_du
METAS["total"] = METAS.get("verde",0)+METAS.get("azul",0)+METAS.get("amarelo",0)

def fmt(n):
    if n is None: return "—"
    return "R$ " + "{:,.0f}".format(n).replace(",", ".")
def abrev(n):
    if n is None: return "—"
    a = abs(n); s = "-" if n<0 else ""
    if a>=1_000_000: return f"{s}{a/1_000_000:.1f}M".replace(".", ",")
    if a>=1000: return f"{s}{round(a/1000)}K"
    return f"{s}{round(a)}"
def ordinal(n): return f"{n}º"

ultimo = DIAS[-1]
def kpi_card(nome, classe, realizado_ate_hoje, proj_fechamento, meta):
    pct = (proj_fechamento/meta*100) if meta>0 else 0
    cor = "var(--pos)" if pct>=100 else ("var(--amber)" if pct>=85 else "var(--neg)")
    meta_txt = abrev(meta) if meta>0 else "—"
    pct_txt = f"{pct:.0f}%" if meta>0 else "—"
    return f'''<div class="kpi {classe}">
<div class="titulo"><span>{nome}</span><span class="pct" style="color:{cor}">{pct_txt}</span></div>
<div class="valor-principal">{abrev(proj_fechamento)} <span class="de">proj.</span></div>
<div class="linha"><span>Meta</span><b>{meta_txt}</b></div>
<div class="linha"><span>Até hoje (DU {HOJE_DU_INDEX+1})</span><b>{abrev(realizado_ate_hoje)}</b></div>
<div class="barra-bg"><div class="barra-fill" style="width:{min(pct,100)}%;background:{cor}"></div></div>
</div>'''

hoje_row = DIAS[HOJE_DU_INDEX]
kpis_html = (
    kpi_card("Total","total", hoje_row["cum_total"], ultimo["cum_total"], METAS["total"]) +
    kpi_card("Verde","verde", hoje_row["cum_verde"], ultimo["cum_verde"], METAS["verde"]) +
    kpi_card("Azul","azul", hoje_row["cum_azul"], ultimo["cum_azul"], METAS["azul"]) +
    kpi_card("Amarelo","amarelo", hoje_row["cum_amarelo"], ultimo["cum_amarelo"], METAS["amarelo"])
)

linhas_html = ""
for i,d in enumerate(DIAS):
    cls = "hoje" if d["tipo"]=="H" else ("previsto" if d["tipo"]=="P" else "")
    linhas_html += f'''<tr class="{cls}">
<td>{ordinal(i+1)}</td>
<td>{fmt(d["verde"])}</td><td>{fmt(d["cum_verde"])}</td>
<td>{fmt(d["azul"])}</td><td>{fmt(d["cum_azul"])}</td>
<td>{fmt(d["amarelo"])}</td><td>{fmt(d["cum_amarelo"])}</td>
<td>{fmt(d["verde"]+d["azul"]+d["amarelo"])}</td><td>{fmt(d["cum_total"])}</td>
</tr>'''

total_row = f'''<td>Fecham.</td>
<td></td><td>{fmt(ultimo["cum_verde"])}</td>
<td></td><td>{fmt(ultimo["cum_azul"])}</td>
<td></td><td>{fmt(ultimo["cum_amarelo"])}</td>
<td></td><td>{fmt(ultimo["cum_total"])}</td>'''

agora = datetime.datetime.now()
MESES_NOME = ["janeiro","fevereiro","março","abril","maio","junho","julho","agosto","setembro","outubro","novembro","dezembro"]
mes_nome = MESES_NOME[HOJE.month-1]
gerado_em_txt = f'Atualizado em {agora.day:02d}/{agora.month:02d}/{agora.year} às {agora.hour:02d}:{agora.minute:02d}'

html = f'''<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>CredAluga | Recuperação — Resumo do mês</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
:root{{
  --navy:#0B2E45; --navy-soft:#1B4A69; --bg:#DDE4EA; --surface:#FFFFFF; --surface-alt:#F4F7F9;
  --line:#E3EAF0; --text:#0B2E45; --text-soft:#5A6B7A;
  --cyan-1:#00C1E8; --cyan-2:#66D9F2; --cyan-3:#00A1E8; --grey-light:#F0F0F0;
  --pos:#2E9E5B; --neg:#E2574C; --amber:#F28C28;
  --verde:#2E9E5B; --azul:#2F6FD1; --amarelo:#D6A400;
  --radius:14px; --shadow:0 2px 10px rgba(11,46,69,.08);
  --font:'Poppins','Montserrat','Jost','Century Gothic','Questrial','Trebuchet MS',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;
}}
*{{box-sizing:border-box}}
html,body{{margin:0}}
body{{background:var(--bg);font-family:var(--font);font-weight:300;color:var(--text);-webkit-font-smoothing:antialiased;
  padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}}
.wrap{{max-width:1180px;margin:0 auto;padding:24px 20px 56px}}
.header{{position:relative;overflow:hidden;border-radius:var(--radius);
  background:linear-gradient(120deg,var(--navy) 0%,var(--navy-soft) 100%);color:#fff;padding:26px 30px}}
.header .rail{{display:flex;justify-content:space-between;gap:16px;font-size:9.5px;font-weight:400;
  letter-spacing:.18em;text-transform:uppercase;color:rgba(255,255,255,.62);margin-bottom:16px;flex-wrap:wrap}}
.header h1{{margin:0;font-size:24px;font-weight:700;letter-spacing:-.01em}}
.header h1 .light{{font-weight:300}}
.header p{{margin:6px 0 0;font-weight:300;font-size:13px;color:rgba(255,255,255,.8);max-width:74ch}}
.janelas{{position:absolute;inset:0;pointer-events:none}}
.janelas svg{{position:absolute;stroke:var(--cyan-1);fill:none;stroke-width:2;stroke-linejoin:round}}
.j1{{width:200px;top:-42px;right:60px;opacity:.28;transform:rotate(-6deg)}}
.j2{{width:270px;top:-28px;right:-70px;opacity:.18;transform:rotate(4deg)}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-top:14px}}
.kpi{{background:var(--surface);border-radius:10px;box-shadow:var(--shadow);padding:11px 13px;border-top:3px solid var(--line)}}
.kpi.total{{border-top-color:var(--navy)}} .kpi.verde{{border-top-color:var(--verde)}}
.kpi.azul{{border-top-color:var(--azul)}} .kpi.amarelo{{border-top-color:var(--amarelo)}}
.kpi .titulo{{font-size:11px;font-weight:600;margin-bottom:6px;display:flex;justify-content:space-between;align-items:baseline}}
.kpi .titulo .pct{{font-size:14px;font-weight:700}}
.kpi .valor-principal{{font-size:19px;font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:-.01em}}
.kpi .valor-principal .de{{font-size:11px;font-weight:400;color:var(--text-soft)}}
.kpi .linha{{display:flex;justify-content:space-between;font-size:10.5px;color:var(--text-soft);padding:2px 0}}
.kpi .linha b{{color:var(--text);font-weight:600;font-variant-numeric:tabular-nums}}
.barra-bg{{background:var(--surface-alt);border-radius:4px;height:5px;width:100%;overflow:hidden;margin-top:6px}}
.barra-fill{{height:100%;border-radius:4px}}
.panel{{background:var(--surface);border-radius:var(--radius);box-shadow:var(--shadow);padding:18px 20px;margin-top:14px}}
.panel h2{{margin:0 0 2px;font-size:15.5px;font-weight:700}}
.panel h2 .light{{font-weight:300}}
.panel .sub{{margin:0 0 12px;font-size:11.5px;color:var(--text-soft)}}
.legend{{display:flex;gap:14px;flex-wrap:wrap;font-size:10.5px;color:var(--text-soft);margin-bottom:10px}}
.legend span{{display:inline-flex;align-items:center;gap:5px}}
.dot{{width:8px;height:8px;border-radius:50%;display:inline-block}}
.table-scroll{{overflow-x:auto}}
table{{width:100%;border-collapse:collapse;font-size:12px}}
th{{background:var(--surface-alt);font-size:9px;font-weight:500;letter-spacing:.05em;text-transform:uppercase;
  color:var(--text-soft);text-align:center;padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap}}
th.grp{{text-align:center;color:#fff;border-bottom:none;font-size:10.5px}}
th.grp.verde{{background:var(--verde)}} th.grp.azul{{background:var(--azul)}} th.grp.amarelo{{background:var(--amarelo)}} th.grp.total{{background:var(--navy)}}
th:first-child,td:first-child{{text-align:center;position:sticky;left:0;background:var(--surface-alt);z-index:2;font-weight:600}}
td{{padding:6px 8px;border-bottom:1px solid var(--line);text-align:center;font-variant-numeric:tabular-nums}}
tbody tr:nth-child(even) td{{background:#FBFCFD}}
tbody tr:nth-child(even) td:first-child{{background:#F4F7F9}}
tr.hoje td{{background:#FFF3E0!important}}
tr.hoje td:first-child{{background:#FDE7C4!important}}
tr.previsto td{{color:#A7B2BC}}
tr.previsto td:first-child{{color:var(--text-soft)}}
tfoot td{{font-weight:700;border-top:2px solid var(--navy);border-bottom:none;background:var(--surface-alt)}}
.note{{background:#FFF8E1;border-left:3px solid #E8C55A;border-radius:0 10px 10px 0;
  padding:12px 16px;margin-top:14px;font-size:11.5px;line-height:1.5}}
.foot{{margin-top:18px;font-size:10.5px;color:var(--text-soft);line-height:1.6}}
</style>
</head>
<body>
<div class="wrap">
  <header class="header">
    <div class="janelas">
      <svg class="j1" viewBox="0 0 200 170"><path d="M14 26q0-9 9-10L168 4q9-1 9 9l0 127q0 9-9 10L23 165q-9 1-9-9Z"/></svg>
      <svg class="j2" viewBox="0 0 200 170"><path d="M14 26q0-9 9-10L168 4q9-1 9 9l0 127q0 9-9 10L23 165q-9 1-9-9Z"/></svg>
    </div>
    <div class="rail">
      <span>CredAluga · Recuperação</span>
      <span>{gerado_em_txt}</span>
    </div>
    <h1>pagamento <span class="light">— realizado x previsto, por dia útil</span></h1>
    <p>Verde (antes do desembolso), Azul (depois do desembolso), Amarelo (direto na imobiliária) — {mes_nome}/{str(HOJE.year)[2:]}.</p>
  </header>

  <section class="kpis">{kpis_html}</section>

  <section class="panel">
    <h2>{mes_nome}/{str(HOJE.year)[2:]} <span class="light">acumulado por dia útil</span></h2>
    <p class="sub">Até o DU {HOJE_DU_INDEX+1} é realizado. Daí em diante, previsão (acordos já existentes + produção futura esperada, pelo prazo histórico). Linha clara = hoje.</p>
    <div class="legend">
      <span><span class="dot" style="background:var(--verde)"></span>Verde</span>
      <span><span class="dot" style="background:var(--azul)"></span>Azul</span>
      <span><span class="dot" style="background:var(--amarelo)"></span>Amarelo</span>
      <span style="color:#A7B2BC">texto claro = previsto</span>
    </div>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th rowspan="2" style="vertical-align:bottom">DU</th>
            <th class="grp verde" colspan="2">Verde</th>
            <th class="grp azul" colspan="2">Azul</th>
            <th class="grp amarelo" colspan="2">Amarelo</th>
            <th class="grp total" colspan="2">Total</th>
          </tr>
          <tr>
            <th>Dia</th><th>Acum.</th>
            <th>Dia</th><th>Acum.</th>
            <th>Dia</th><th>Acum.</th>
            <th>Dia</th><th>Acum.</th>
          </tr>
        </thead>
        <tbody>{linhas_html}</tbody>
        <tfoot><tr>{total_row}</tr></tfoot>
      </table>
    </div>
  </section>

  <div class="note">
    <strong>Como projetamos os dias a vencer.</strong> Somamos (1) os acordos já existentes com vencimento futuro, pela taxa calibrada de cada prazo, e (2) uma estimativa de produção futura — a média histórica de quanto se fecha por dia útil, distribuída pelos mesmos prazos e taxas. Amarelo usa média diária simples, fora desse modelo.
  </div>

  <div class="foot">Fonte: Metabase/Databricks, CredAluga Databricks Aws · views.siscobra_pagamentos, views.siscobra_provisionamento, views.inadimplencia_oficial · Uso interno. Página atualizada automaticamente, sem necessidade de acesso ao Claude.</div>
</div>
</body>
</html>'''

with open(os.path.join(BASE, "index.html"), "w") as f:
    f.write(html)
print("OK - gerado para", HOJE.isoformat(), "DU", HOJE_DU_INDEX+1, "de", TOTAL)
