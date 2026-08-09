import zipfile, re, shutil, os, numpy as np, pandas as pd, pickle
import model, json

SRC='/root/.claude/uploads/758dc484-8eb7-5c8d-961d-9f5e1a4f0d68/7fdd534d-T2_Campaign_Model_3.xlsx'
OUT='/home/user/YS/T2_Campaign_Model_4.xlsx'

im   = pd.read_pickle('rowest.pkl')
T30  = pd.read_pickle('T30.pkl')
CE   = pd.read_pickle('CE.pkl')
meta = pickle.load(open('meta.pkl','rb'))
VAL  = json.load(open('valid.json'))
SEG  = meta['SEG']

# ---------------------------------------------------------------- helpers
def esc(s):
    return (str(s).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
                  .replace('"','&quot;'))
def col(n):
    s=''
    while n>0:
        n,r=divmod(n-1,26); s=chr(65+r)+s
    return s
class Sheet:
    def __init__(self): self.rows=[]; self.r=0
    def add(self, cells, ht=None):
        """cells: list of (value, style) or None"""
        self.r+=1
        xs=[]
        for i,cv in enumerate(cells,1):
            if cv is None: continue
            v,s=cv
            if v is None or v=='': continue
            ref=f'{col(i)}{self.r}'
            if isinstance(v,(int,float,np.integer,np.floating)):
                if isinstance(v,float) and (np.isnan(v) or np.isinf(v)): continue
                xs.append(f'<c r="{ref}" s="{s}" t="n"><v>{repr(float(v)) if not float(v).is_integer() else int(v)}</v></c>')
            else:
                xs.append(f'<c r="{ref}" s="{s}" t="inlineStr"><is><t xml:space="preserve">{esc(v)}</t></is></c>')
        h=f' ht="{ht}" customHeight="true"' if ht else ''
        self.rows.append(f'<row r="{self.r}"{h}>'+''.join(xs)+'</row>')
    def blank(self,n=1):
        for _ in range(n): self.add([])
    def xml(self, widths, ncol):
        cols=''.join(f'<col collapsed="false" customWidth="true" hidden="false" outlineLevel="0" max="{i}" min="{i}" style="0" width="{w}"/>'
                     for i,w in enumerate(widths,1))
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
          '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          '<sheetPr filterMode="false"><tabColor rgb="FF1F6FB4"/></sheetPr>'
          f'<dimension ref="A1:{col(ncol)}{self.r}"/>'
          '<sheetViews><sheetView showFormulas="false" showGridLines="true" showRowColHeaders="true" '
          'showZeros="true" rightToLeft="false" tabSelected="false" view="normal" topLeftCell="A1" '
          'colorId="64" zoomScale="100" zoomScaleNormal="100" workbookViewId="0">'
          '<selection pane="topLeft" activeCell="A1" activeCellId="0" sqref="A1"/></sheetView></sheetViews>'
          '<sheetFormatPr defaultColWidth="8.68" defaultRowHeight="15"/>'
          f'<cols>{cols}</cols><sheetData>'+''.join(self.rows)+'</sheetData></worksheet>')

TITLE,SUB,HEAD,LBL,TXT = 1,2,3,4,5
GREY, NUM, NUM1, PCT1, PCT2, MULT = 11,12,14,21,22,17
BOLD = 4

# ---------------------------------------------------------------- doc sheet
sh=Sheet()
sh.add([('T2 CAMPAIGN — DAILY ORDER ESTIMATION MODEL (Input!V)',TITLE)],16.15)
sh.add([('Yemeksepeti · Estimated couponed (T2) orders per day per vendor x coupon construct x usage limit. '
         'Fitted on Jan–Jul 2026 voucher-level history (HIST_T2_Log) + L3M vendor profile (DATA_Entity). '
         'All values assume Campaign City Scope = ALL.',SUB)],22.35)
sh.blank()

sh.add([('1 · WHAT Input!V NOW CONTAINS',HEAD)])
sh.add([('Definition',LBL),('Expected number of COUPONED (T2) orders per campaign day — not the vendor total daily orders.',TXT)])
sh.add([('Granularity',LBL),('One estimate per Input row = entity x coupon construct (150/400, 200/600, 250/1000) x usage limit (1, 3). 4,861 entities x 6 = 29,166 rows.',TXT)])
sh.add([('City scope',LBL),('All rows assume ALL cities. If a brand is later restricted to a city subset, scale V by that subset share of the brand L3M GMV (DATA_CityMatrix).',TXT)])
sh.add([('Important',LBL),('The 6 rows of a brand are ALTERNATIVES. When planning, keep the Daily Order Est. only on the construct/usage-limit row that will actually run and set the other 5 to 0 — otherwise cost is multi-counted.',TXT)])
sh.add([('Input!U',LBL),('Hist. T2 Daily Orders — the entity actually observed T2 daily orders in Jan–Jul 2026 (order-weighted across its campaign months). 0 = no T2 history. Reference only, same value on all 6 rows.',TXT)])
sh.blank()

sh.add([('2 · FORMULA',HEAD)])
sh.add([('Daily Order Est.',LBL),('= A(vendor) x Index^b1 x DiscountDepth%^b2 x UsageLimitFactor x L3M daily orders   [capped at 100% of L3M daily orders]',TXT)])
sh.add([('Index',LBL),('MOV / L3M AOV — same definition as Input!S. Clipped to the observed support [0.19 ; 3.10]; no extrapolation outside the historical range.',TXT)])
sh.add([('Discount Depth %',LBL),('Coupon amount / MOV. 150/400 = 37.5% · 200/600 = 33.3% · 250/1000 = 25.0%.',TXT)])
sh.add([('L3M daily orders',LBL),('DATA_Entity L3M Orders / 91.',TXT)])
sh.add([('A(vendor)',LBL),('TOP30: brand-specific coefficient from that brand own T2 history (section 5). Rest: VMM 2.0 segment rate x (L3M AOV / 450)^g (section 4).',TXT)])
sh.blank()

sh.add([('3 · PARAMETERS',HEAD)])
sh.add([('Parameter',BOLD),('Value',BOLD),('Where it comes from',BOLD)])
P=[('b1 — Index elasticity',model.B_IDX,'Within-brand fixed-effect regression on Jan–Jul voucher history: holding coupon amount fixed, d ln(orders)/d ln(MOV) = -2.32; net of the depth term this leaves -1.20 on the index. Lower index (MOV closer to AOV) => more redemption.'),
   ('b2 — Discount depth elasticity',model.B_DR,'Same regression, identified on entity x MOV pairs that ran two different coupon amounts in burst campaigns (e.g. Maydonoz 150/400 vs 200/400: 54.9% -> 89.0%).'),
   ('g — Vendor AOV elasticity',model.G_AOV,'Cross-vendor: high-AOV vendors convert coupons at a structurally lower rate at the same index. Fitted on 1,004 entities with campaign history.'),
   ('Usage limit 3 factor',model.UL[3],'Reference case (the fitted history is treated as usage-limit-3 behaviour).'),
   ('Usage limit 1 factor',model.UL[1],'Assumption carried over from Model 1/2: same construct at usage limit 1 delivers 70% of usage limit 3.'),
   ('Index clip (min / max)',None,'0.19 / 3.10 — 1st percentile and maximum of the index observed in real T2 campaigns.'),
   ('Penetration cap',model.PEN_CAP,'Couponed orders capped at 100% of the vendor L3M daily orders. No row of the 29,166 reaches the cap.'),
   ('Shrinkage half-weight',model.SHRINK,'A TOP30 brand needs 20,000 historical campaign orders for its own history to carry 50% weight; the remainder comes from its 3 nearest peers (size + AOV).'),
   ('AOV reference',model.AOV_REF,'TL — the AOV at which the segment rates in section 4 are quoted.')]
for n,v,src in P:
    sh.add([(n,LBL),(v if v is not None else '0.19 / 3.10',NUM1 if isinstance(v,float) else GREY),(src,TXT)])
sh.blank()

sh.add([('4 · REST SCOPE — VMM 2.0 SEGMENT RATES  (all vendors outside the TOP30)',HEAD)])
sh.add([('Read as: at a 450 TL AOV vendor, this share of its normal daily orders becomes a T2 couponed order. '
         'Vendors with a higher AOV get proportionally less (x (AOV/450)^-1.48), lower AOV more.',TXT)])
sh.add([('VMM 2.0 Class',BOLD),('Segment rate A',BOLD),('T2 % of daily orders'+' '+'150/400 · UL3',BOLD),
        ('200/600 · UL3',BOLD),('250/1000 · UL3',BOLD),('150/400 · UL1',BOLD),('Entities the rate is fitted on',BOLD),
        ('Campaign orders behind it',BOLD)])
segstat=CE[~CE['Entity Key'].isin(T30['Entity Key'])].groupby('VMM 2.0 Class').agg(n=('c_e','size'),o=('camp_orders','sum'))
order=['Must Have','Volume','Growth','Rest','Out of VMM list']
for s in order:
    if s not in SEG.index: continue
    A=float(SEG[s])
    r=[(s,LBL),(A,MULT)]
    for dep,mv,ul in [(150,400,3),(200,600,3),(250,1000,3),(150,400,1)]:
        r.append((min(1.0,A*model.Kfac(mv,dep,model.AOV_REF)*model.UL[ul]),PCT1))
    r+= [(float(segstat.loc[s,'n']),NUM),(float(segstat.loc[s,'o']),NUM)]
    sh.add(r)
sh.add([('Not in the list',LBL),(float(np.median(list(SEG.values))),MULT),None,None,None,None,
        ('fallback = median of the 5 segments',TXT)])
sh.blank()
_Ag=float(SEG['Growth']); _a=_Ag*(380/450.)**model.G_AOV; _k=float(model.Kfac(600,200,380.))
sh.add([('Worked example',LBL),(f'A "Growth" vendor, AOV 380 TL, 60 orders/day, construct 200/600, usage limit 3:  '
        f'A = {_Ag:.3f} x (380/450)^{model.G_AOV} = {_a:.3f} · Index = 600/380 = 1.58 · Depth% = 33.3% · '
        f'K = 1.58^{model.B_IDX} x 0.333^{model.B_DR} = {_k:.3f} · A x K x 1.00 = {_a*_k*100:.1f}% of daily orders = {_a*_k*60:.1f} orders/day.',TXT)])
sh.blank()

sh.add([('5 · TOP30 SCOPE — BRAND-BY-BRAND  (top 30 by L3M GMV = 51.0% of the 4,861-entity scope GMV)',HEAD)])
sh.add([('Rank',BOLD),('Brand',BOLD),('VMM 2.0',BOLD),('L3M AOV',BOLD),('L3M daily'+' '+'orders',BOLD),
        ('Hist. T2 campaign'+' '+'orders (Jan–Jul)',BOLD),('Own'+' '+'coefficient',BOLD),
        ('Peer'+' '+'coefficient',BOLD),('Weight on'+' '+'own history',BOLD),('Final A',BOLD),
        ('Est. daily orders'+' '+'150/400 · UL3',BOLD),('200/600 · UL3',BOLD),('250/1000 · UL3',BOLD),
        ('Peers used when own history is thin',BOLD)])
est30=(im[(im['Scope']=='TOP30')]
       .pivot_table(index='Entity Key',columns=['Q','R','T'],values='est',aggfunc='first'))
for _,r in T30.sort_values('gmv_rank').iterrows():
    e=est30.loc[r['Entity Key']]
    sh.add([(int(r['gmv_rank']),NUM),(r['name'],TXT),(r['vmm'],TXT),(r['aov'],NUM1),(r['L3Md'],NUM),
            (r['camp_orders'],NUM),
            (None if pd.isna(r['c_own']) else float(r['c_own']),MULT),(float(r['c_peer']),MULT),
            (float(r['w']),PCT1),(float(r['c_final']),MULT),
            (float(e[(150.0,400.0,3.0)]),NUM),(float(e[(200.0,600.0,3.0)]),NUM),(float(e[(250.0,1000.0,3.0)]),NUM),
            (r['peers'] if (pd.isna(r['c_own']) or r['w']<0.9) else '',GREY)])
sh.blank()
sh.add([('No own T2 history',LBL),('Burger King, Popeyes, Köfteci Yusuf, Tavuk Dünyası, SushiCo and KFC never ran a qualifying T2 construct in Jan–Jul 2026. '
        'Their coefficient is transferred from the 3 nearest TOP30 brands in (log daily orders, log AOV) space that do have solid history, re-scaled to the brand own AOV. These 6 brands carry the widest uncertainty — Burger King above all, since no brand of its size has a 150/400 reference.',TXT)])
sh.add([('Thin own history',LBL),('Ohannes Burger, Burger Yiyelim, Pizza Bulls and Adile Sultan have <20k campaign orders, so their estimate is mostly peer-driven (see the Weight column).',TXT)])
sh.blank()

sh.add([('6 · VALIDATION (back-test on the Jan–Jul campaign history)',HEAD)])
sh.add([('Metric',BOLD),('Result',BOLD),('Note',BOLD)])
V=[('Observations',f"{VAL['all']['n']:,} entity x construct x month real campaigns",'depth >= 100 TL, MOV >= 250 TL, >= 5 live days, >= 50 orders, dominant construct of the month'),
   ('Total couponed orders — Rest scope',f"{VAL['rest']['ordwtd']:.2f}x actual",'Predicted / actual total couponed orders. The segment rates are calibrated so this is 1.00'),
   ('Total couponed orders — TOP30',f"{VAL['top30']['ordwtd']:.2f}x actual",'Same measure on the 30 brands own campaigns'),
   ('Median vendor-level error',f"{VAL['all']['med']:.2f}x",'Median of predicted / actual across the individual campaigns'),
   ('Share within 2x — all',f"{VAL['all']['w2']*100:.0f}%",'Vendor-level dispersion. This is a planning model, not a per-vendor forecast'),
   ('Share within 2x — TOP30',f"{VAL['top30']['w2']*100:.0f}%",'The TOP30 are far tighter because each brand uses its own history'),
   ('Brand spot checks','McDonald 150/600: 4,096 model vs 4,257 actual · Terra Pizza 150/500: 1,413 vs 1,568 · Saloon Burger 150/400: 768 vs 848 · Komagene 150/400: 8,804 vs 12,335','Model output vs what the brand actually delivered on that exact construct in Jan-Jul 2026'),
   ('Within-brand index ladder','Pasaport Pizza actual: MOV 300 -> 27.8% · 450 -> 24.3% · 500 -> 20.6% · 600 -> 18.0% · 650 -> 10.2% of daily orders','The observed MOV ladders are what identifies the index elasticity')]
for a,b,c in V: sh.add([(a,LBL),(b,TXT),(c,GREY)])
sh.blank()

sh.add([('7 · ASSUMPTIONS & LIMITS',HEAD)])
Lm=[('Campaign-day basis','The estimate is orders per LIVE day, and it is a gross couponed-order count. Organic cannibalisation / incrementality is NOT modelled — a share of these orders would have happened anyway.'),
    ('Usage limit','No usage-limit field exists in the voucher history, so the fitted level is treated as usage-limit 3 and usage-limit 1 is set to 70% of it. This is an assumption, not a measurement.'),
    ('Static L3M base','AOV and order volumes are frozen at L3M. Aug–Dec seasonality, vendor growth/churn and price inflation are not reflected.'),
    ('Non-participants','3,824 of the 4,861 entities never ran a T2 construct in Jan–Jul. They get the segment rate of vendors that DID participate, which is likely optimistic for vendors that were deliberately excluded.'),
    ('Simultaneity','Every brand is estimated as if it were the only one running. A calendar where hundreds of brands are live on the same day would cannibalise across brands.'),
    ('Extreme constructs','250/1000 sits at index > 2 for most vendors — near the top of the observed range. Those estimates rest on the thinnest historical evidence.'),
    ('City scope','Estimates are ALL-cities. City-restricted plans must be scaled down by the city GMV share.')]
for a,b in Lm: sh.add([(a,LBL),(b,TXT)])
sh.blank()
sh.add([('Data sources',LBL),('HIST_T2_Log (Jan–Jul 2026 voucher-level orders and live days, 8,607 entity x construct rows) · DATA_Entity (L3M orders, AOV, GMV, VMM 2.0 class of the 4,861 scope entities).',TXT)])
sh.add([('Version',LBL),('T2_Campaign_Model_4 — Input!V pre-filled. Model 3 structure, formulas and calendar are unchanged.',GREY)])

new_sheet_xml = sh.xml([34,30,16,12,14,18,14,14,14,12,16,16,16,60], 14)

# ---------------------------------------------------------------- patch package
V_VALS={int(r.xlrow):float(r.est)        for r in im.itertuples()}
U_VALS={int(r.xlrow):float(r.hist_daily) for r in im.itertuples()}
def numtxt(x):
    return str(int(x)) if float(x).is_integer() else repr(round(float(x),4))

zin=zipfile.ZipFile(SRC)
sheet3=zin.read('xl/worksheets/sheet3.xml')
def repl(m, table):
    row=int(m.group(2))
    v=table.get(row)
    if v is None: return m.group(0)
    return f'<c r="{m.group(1).decode()}{row}" s="{m.group(3).decode()}" t="n"><v>{numtxt(v)}</v></c>'.encode()
sheet3=re.sub(rb'<c r="(U)(\d+)" s="(\d+)" t="n"><v>0</v></c>', lambda m: repl(m,U_VALS), sheet3)
sheet3=re.sub(rb'<c r="(V)(\d+)" s="(\d+)" t="n"><v>0</v></c>', lambda m: repl(m,V_VALS), sheet3)

# README / READ ME_TR pointer rows
def append_note(xml, a, b):
    xml=xml.decode()
    last=max(int(x) for x in re.findall(r'<row r="(\d+)"',xml))
    r1,r2=last+2,last+3
    add=(f'<row r="{r1}"><c r="A{r1}" s="3" t="inlineStr"><is><t>{esc(a[0])}</t></is></c>'
         f'<c r="B{r1}" s="3"/></row>'
         f'<row r="{r2}"><c r="A{r2}" s="4" t="inlineStr"><is><t>{esc(b[0])}</t></is></c>'
         f'<c r="B{r2}" s="5" t="inlineStr"><is><t>{esc(b[1])}</t></is></c></row>')
    xml=xml.replace('</sheetData>',add+'</sheetData>')
    xml=re.sub(r'<dimension ref="A1:B\d+"/>',f'<dimension ref="A1:B{r2}"/>',xml)
    return xml.encode()
s1=append_note(zin.read('xl/worksheets/sheet1.xml'),
    ('7 · DAILY ORDER ESTIMATION  [NEW]',),
    ('Input!V is pre-filled','Campaign Daily Order Est. is no longer blank: every row carries a modelled couponed-order estimate (ALL cities). Method, parameters, segment rates, the TOP30 brand table and the back-test are on the MODEL_OrderEst sheet.'))
s2=append_note(zin.read('xl/worksheets/sheet2.xml'),
    ('7 · GUNLUK SIPARIS TAHMINI  [YENI]',),
    ('Input!V dolu geliyor','Campaign Daily Order Est. artik bos degil: her satirda modellenmis kuponlu siparis tahmini var (TUM sehirler). Yontem, parametreler, VMM segment oranlari, TOP30 marka tablosu ve back-test MODEL_OrderEst sayfasinda.'))

wb=zin.read('xl/workbook.xml').decode().replace(
    '</sheets>','<sheet name="MODEL_OrderEst" sheetId="12" state="visible" r:id="rId15"/></sheets>')
rels=zin.read('xl/_rels/workbook.xml.rels').decode().replace('</Relationships>',
    '<Relationship Id="rId15" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet12.xml"/></Relationships>')
ct=zin.read('[Content_Types].xml').decode().replace('</Types>',
    '<Override PartName="/xl/worksheets/sheet12.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')

override={'xl/worksheets/sheet3.xml':sheet3,'xl/worksheets/sheet1.xml':s1,'xl/worksheets/sheet2.xml':s2,
          'xl/workbook.xml':wb.encode(),'xl/_rels/workbook.xml.rels':rels.encode(),
          '[Content_Types].xml':ct.encode()}
os.makedirs(os.path.dirname(OUT),exist_ok=True)
with zipfile.ZipFile(OUT,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as zo:
    for it in zin.infolist():
        zo.writestr(it.filename, override.get(it.filename, zin.read(it.filename)))
    zo.writestr('xl/worksheets/sheet12.xml', new_sheet_xml)
print('written', OUT, os.path.getsize(OUT)/1e6,'MB')
