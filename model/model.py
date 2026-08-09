import pandas as pd, numpy as np

# ---------------- model parameters ----------------
B_IDX   = -1.20   # index (MOV/AOV) elasticity      -- within-brand FE estimate
B_DR    =  1.10   # discount-depth (Depth/MOV) elast.-- within-brand FE estimate, burst campaigns
G_AOV   = -1.48   # vendor-level AOV elasticity of the response coefficient
IDX_LO, IDX_HI = 0.19, 3.10   # observed index support -> no extrapolation
UL      = {1:0.70, 3:1.00}    # usage-limit factor (UL1 = 70% of UL3)
SHRINK  = 20000.0             # campaign orders needed for 50% weight on own history
PEN_CAP = 1.00                # coupon orders cannot exceed L3M daily orders
AOV_REF = 450.0

def Kfac(mov, depth, aov):
    idx = np.clip(np.asarray(mov,float)/np.asarray(aov,float), IDX_LO, IDX_HI)
    return idx**B_IDX * (np.asarray(depth,float)/np.asarray(mov,float))**B_DR

def build():
    ent = pd.read_pickle('ent.pkl').copy()
    ent['L3Md'] = ent['L3M Orders']/91.0
    ranked = ent.sort_values('L3M GMV',ascending=False).reset_index(drop=True)
    ranked['gmv_rank'] = range(1,len(ranked)+1)
    top30 = set(ranked.head(30)['Entity Key'])

    L = pd.read_pickle('long.pkl').replace([np.inf,-np.inf],np.nan)
    R = L[(L['depth']>=100)&(L['mov']>=250)&(L['days']>=5)&(L['orders']>=50)
          &(L['L3M_daily_orders']>0)&(L['L3M AOV']>0)].copy()
    R = R[R['orders']==R.groupby(['Entity Key','month'])['orders'].transform('max')].copy()   # campaign-mode rows
    R['idx']=R['mov']/R['L3M AOV']; R['dr']=R['depth']/R['mov']
    R['daily']=R['orders']/R['days']; R['pen']=R['daily']/R['L3M_daily_orders']
    R = R[(R['pen']>0.002)&(R['pen']<2)].copy()
    R['K']=Kfac(R['mov'],R['depth'],R['L3M AOV']); R['c_r']=R['pen']/R['K']

    CE = R.groupby('Entity Key').apply(lambda d: pd.Series({
            'c_e': np.average(d['c_r'],weights=d['orders']),
            'hist_daily': np.average(d['daily'],weights=d['orders']),
            'camp_orders': d['orders'].sum(), 'n_obs': len(d)}), include_groups=False).reset_index()
    CE = CE.merge(ent[['Entity Key','Chain / Vendor Name','VMM 2.0 Class','L3M AOV','L3Md','L3M GMV']],on='Entity Key')
    CE['a_e'] = CE['c_e']/(CE['L3M AOV']/AOV_REF)**G_AOV

    # ---- segment rates (non-TOP30 population), calibrated to reproduce actual volume ----
    nt = CE[~CE['Entity Key'].isin(top30)]
    SEG_RAW = nt.groupby('VMM 2.0 Class')['a_e'].median()
    Rn = R[~R['Entity Key'].isin(top30)]
    p  = np.clip(Rn['VMM 2.0 Class'].map(SEG_RAW)*(Rn['L3M AOV']/AOV_REF)**G_AOV*Rn['K'],0,PEN_CAP)
    LAM = float(Rn['orders'].sum()/(p*Rn['days']*Rn['L3M_daily_orders']).sum())   # total couponed orders match
    SEG = (SEG_RAW*LAM)
    SEG_DEFAULT = float(SEG.median())

    # ---- TOP30 brand coefficients ----
    t30 = ranked.head(30).merge(CE[['Entity Key','c_e','camp_orders','hist_daily','n_obs']],on='Entity Key',how='left')
    t30[['camp_orders','n_obs']] = t30[['camp_orders','n_obs']].fillna(0.0)
    strong = t30[t30['camp_orders']>=SHRINK].copy()
    sx=np.log(strong['L3Md'].values); sy=np.log(strong['L3M AOV'].values)
    mx,sdx,my,sdy = sx.mean(),sx.std(),sy.mean(),sy.std()
    rows=[]
    for _,r in t30.iterrows():
        d=np.hypot((sx-mx)/sdx-(np.log(r['L3Md'])-mx)/sdx,(sy-my)/sdy-(np.log(r['L3M AOV'])-my)/sdy)
        s=strong.assign(dist=d); s=s[s['Entity Key']!=r['Entity Key']].nsmallest(3,'dist')
        # transfer the peers' AOV-neutral coefficient, then re-apply the target brand's own AOV
        a_peer=float((s['c_e']/(s['L3M AOV']/AOV_REF)**G_AOV).median())
        c_peer=a_peer*(r['L3M AOV']/AOV_REF)**G_AOV
        peers='; '.join(s['Chain / Vendor Name'])
        own=r['c_e']; w=0.0 if pd.isna(own) else r['camp_orders']/(r['camp_orders']+SHRINK)
        rows.append(dict(gmv_rank=r['gmv_rank'],**{'Entity Key':r['Entity Key']},
            name=r['Chain / Vendor Name'],vmm=r['VMM 2.0 Class'],aov=r['L3M AOV'],L3Md=r['L3Md'],
            camp_orders=r['camp_orders'],c_own=own,c_peer=c_peer,peers=peers,w=w,
            c_final=c_peer if pd.isna(own) else w*own+(1-w)*c_peer,
            hist_daily=0.0 if pd.isna(r['hist_daily']) else r['hist_daily']))
    T30=pd.DataFrame(rows)
    # TOP30 calibration on their own campaign rows
    Rt=R[R['Entity Key'].isin(top30)].copy()
    cmap=dict(zip(T30['Entity Key'],T30['c_final']))
    pt=np.clip(Rt['Entity Key'].map(cmap)*Rt['K'],0,PEN_CAP)
    LAM30=float(Rt['orders'].sum()/(pt*Rt['days']*Rt['L3M_daily_orders']).sum())
    T30['c_final']=T30['c_final']*LAM30
    return dict(ent=ent,ranked=ranked,top30=top30,R=R,CE=CE,SEG=SEG,SEG_RAW=SEG_RAW,
                SEG_DEFAULT=SEG_DEFAULT,LAM=LAM,LAM30=LAM30,T30=T30)

def estimate_rows(M):
    im=pd.read_pickle('inputmap2.pkl').merge(
        M['ent'][['Entity Key','Chain / Vendor Name','VMM 2.0 Class','Type','L3M AOV','L3Md','L3M GMV','L3M Orders']],
        on='Entity Key',how='left')
    im=im.merge(M['ranked'][['Entity Key','gmv_rank']],on='Entity Key',how='left')
    im['Scope']=np.where(im['Entity Key'].isin(M['top30']),'TOP30','Rest')
    c30=dict(zip(M['T30']['Entity Key'],M['T30']['c_final']))
    im['A']=np.where(im['Scope']=='TOP30', im['Entity Key'].map(c30),
                     im['VMM 2.0 Class'].map(M['SEG']).fillna(M['SEG_DEFAULT'])
                     *(im['L3M AOV'].clip(lower=1)/AOV_REF)**G_AOV)
    ok=(im['L3M AOV']>0)&(im['L3Md']>0)
    im['K']=np.where(ok,Kfac(im['R'],im['Q'],im['L3M AOV'].where(ok,1)),0.0)
    im['ULf']=im['T'].astype(int).map(UL)
    im['pen']=np.clip(im['A'].astype(float)*im['K']*im['ULf'],0,PEN_CAP)
    im['est_raw']=im['pen']*im['L3Md']
    e=im['est_raw']
    im['est']=np.where(e>=10,np.round(e),np.where(e>=1,np.round(e,1),np.round(e,2)))
    hd=dict(zip(M['CE']['Entity Key'],M['CE']['hist_daily']))
    h=im['Entity Key'].map(hd).fillna(0.0)
    im['hist_daily']=np.where(h>=10,np.round(h),np.round(h,1))
    return im
