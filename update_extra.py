"""Validated additional-results feed for the existing Android catalog.

Only independently dated published results are used. Missing fields remain
missing and partial records are explicitly marked. No future estimates.
"""
import concurrent.futures
import itertools
import json
import re
from datetime import datetime, date
from pathlib import Path
from update_4d import MYT, fetch_html, lines_from_html, parse_date, parse_cards

CHECK = "https://www.check4d.org/"
SG_TOTO = "https://www.singaporepools.com.sg/DataFileArchive/Lottery/Output/toto_result_top_draws_en.html"
SG_SWEEP = "https://www.singaporepools.com.sg/en/sweep/Pages/Results.aspx"
SG_SWEEP_ARCHIVE = "https://www.singaporepools.com.sg/DataFileArchive/Lottery/Output/sweep_result_top_draws_en.html"
SG_SWEEP_ALT = "https://www.singaporepools.com.sg/en/product/pages/sweep_results.aspx"
JOM = "https://jomforum.com/4d-result/"
BIG = "https://daily4d.com/big-sweep.php"
SABAH = "https://www.diriwan88.com/cms/"
DMC = "https://cms.damacai.com.my/home"
TOTO_PAST = "https://4dtotal.com/results/past"
STC = "https://stc4d.com/"
SPORTS = "https://www.sportstoto.com.my/"
ZODIAC = {a.lower(): a for a in ('Rat','Ox','Tiger','Rabbit','Dragon','Snake','Horse','Goat','Monkey','Rooster','Dog','Boar')}
ZODIAC['pig'] = 'Boar'
MONTH_DATE = re.compile(r"\b(\d{1,2})[\s-]+(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)[\s-]+(\d{4})\b", re.I)
DRAW = re.compile(r"\bdraw\s*(?:no\.?\s*[:：.]?\s*|#\s*)?(\d{1,5}(?:/\d{2,4})?)\b", re.I)
MONEY = re.compile(r"(?:RM|S\$|\$)\s*\d[\d,]*(?:\.\d{2})?", re.I)
ORD = re.compile(r"^([1-6])(?:st|nd|rd|th)(?:\s+prize)?(?:\s|$|[\u3400-\u9fff])", re.I)
LABELS = ['first','second','third','fourth','fifth','sixth']
CATALOG = set('magnum_jackpot magnum_gold magnum_mgold magnum_life toto_jackpot toto_zodiac toto_fireball toto_5d toto_6d toto_650 toto_655 toto_658 dmc_3d dmc_33d dmc_13jp dmc_3jp sabah_3d sabah_jackpot sabah_lotto sabah_lotto5 sabah_lotto6 sarawak_3d sarawak_jackpot stc_jackpot sg_toto sg_sweep big_sweep'.split())


def any_date(s):
    v = parse_date(s)
    if v:
        return v
    m = MONTH_DATE.search(s)
    if m:
        try:
            return datetime.strptime(f'{m[1]} {m[2][:3]} {m[3]}', '%d %b %Y').date()
        except ValueError:
            pass
    return None


def heading(lines, pattern, start=0):
    return next((i for i in range(start, len(lines)) if re.fullmatch(pattern, lines[i], re.I)), None)


def slice_between(lines, pattern, stops=()):
    i = heading(lines, pattern)
    if i is None:
        return []
    ends = [j for p in stops if (j := heading(lines, p, i+1)) is not None]
    return lines[i+1:min(ends, default=len(lines))]


def dated_card(lines, title, today):
    """A title must immediately precede an explicit date and draw ID."""
    for i, s in enumerate(lines):
        if not re.fullmatch(title, s, re.I):
            continue
        dpos = next((j for j in range(i+1, min(i+10,len(lines))) if any_date(lines[j])), None)
        if dpos is None:
            continue
        d = any_date(lines[dpos])
        if d > today:
            continue
        match = DRAW.search(' '.join(lines[dpos:min(dpos+8,len(lines))]))
        if not match:
            continue
        end = next((j for j in range(dpos+1,len(lines)) if any_date(lines[j])), len(lines))
        return d.isoformat(), match[1], lines[dpos+1:end]
    return None


def money(lines):
    return [re.sub(r'\s+', ' ', v).strip() for v in MONEY.findall(' '.join(lines))]


def numbers(lines, width=None):
    """Read only number cells; do not pick up monetary amounts or draw IDs."""
    out = []
    for s in lines:
        if re.fullmatch(r'[\d\s+*_-]+',s):
            out.extend(n for n in re.findall(r'\d+',s) if width is None or len(n)==width)
    return out


def row(label, nums=None, bonus=None, amount=None, **extra):
    obj = {'label': label}
    if nums: obj['numbers'] = nums
    if bonus: obj['bonus'] = bonus
    if amount: obj['amount'] = amount
    obj.update(extra)
    return obj


def record(pid, meta, rows, source, partial=False):
    if pid not in CATALOG or not rows or not meta:
        return None
    d, draw = meta[:2]
    if not draw or not any_date(d):
        return None
    year_suffix = re.fullmatch(r'\d+/([0-9]{2}|[0-9]{4})', draw)
    if year_suffix and str(any_date(d).year)[-len(year_suffix[1]):] != year_suffix[1]:
        return None
    for r in rows:
        if not any(k in r for k in ('numbers','bonus','amount','count')):
            return None
        for k in ('numbers','bonus','patterns'):
            if any(not (re.fullmatch(r'[0-9]{1,8}|(?=.*\d)[0-9_]{2,7}', n) or n.lower() in ZODIAC) for n in r.get(k,[])):
                return None
    return {'product_id':pid,'draw_date':d,'draw_no':draw,'source':source,'rows':rows,'partial':partial}


def ord_segments(lines):
    starts = [(i,int(m[1])) for i,s in enumerate(lines) if (m:=ORD.match(s))]
    result = {}
    for idx,(i,p) in enumerate(starts):
        if p not in result:
            tail = ORD.sub('',lines[i],count=1).strip()
            result[p] = ([tail] if tail else []) + lines[i+1:starts[idx+1][0] if idx+1<len(starts) else len(lines)]
    return result


def three_rows(lines):
    seg=ord_segments(lines)
    out=[]
    for i in range(1,4):
        n=numbers(seg.get(i,[]),3)
        if len(n)!=1: return []
        out.append(row(LABELS[i-1],n))
    return out


def toto_5d(lines):
    seg=ord_segments(lines)
    out=[]
    for i, width in enumerate([5,5,5,4,3,2],1):
        n=numbers(seg.get(i,[]),width)
        if len(n)!=1: return []
        out.append(row(LABELS[i-1],n))
    first=out[0]['numbers'][0]
    if any(out[i]['numbers'][0]!=first[-w:] for i,w in [(3,4),(4,3),(5,2)]): return []
    return out


def toto_6d(lines):
    seg=ord_segments(lines)
    n=numbers(seg.get(1,[]),6)
    if len(n)!=1: return []
    first=n[0]; out=[row('first',n)]
    for i,width in enumerate([5,4,3,2],2):
        expected=[first[:width]+'_'*(6-width),'_'*(6-width)+first[-width:]]
        text=' '.join(seg.get(i,[])).replace('*','_')
        # Accept only the published paired pattern (or explicitly displayed partial numbers).
        pat=re.findall(r'(?<![\d_])[\d_]{6}(?![\d_])',text)
        if sorted(pat)!=sorted(expected):
            short=numbers(seg.get(i,[]),width)
            if short!=[first[:width],first[-width:]]: return []
        out.append(row(LABELS[i-1],expected))
    return out


def lotto_rows(lines, limit, bonus, jackpots=1):
    end=next((i for i,s in enumerate(lines) if re.match(r'^(?:lotto\s+)?jackpot',s,re.I)),len(lines))
    nums=numbers(lines[:end]); need=6+int(bonus)
    if len(nums)!=need or any(not 1<=int(n)<=limit for n in nums) or len(set(map(int,nums)))!=need:
        return []
    nums=[n.zfill(2) for n in nums]
    amounts=money(lines[end:])
    out=[row('winning',nums[:6],nums[6:])]
    if len(amounts)>=jackpots:
        out.extend(row('jackpot' if jackpots==1 else f'jackpot{i+1}',amount=a) for i,a in enumerate(amounts[:jackpots]))
    return out


def jackpot_rows(lines, base, want=2):
    """Published amounts; pair data limited to same-draw 4D result."""
    i=next((i for i,s in enumerate(lines) if re.match(r'^(?:4d\s+|1\+3d\s+)?jackpot\s*1\b',s,re.I)),None)
    if i is None: return []
    end=next((j for j in range(i+1,len(lines)) if re.search(r'next draw|estimated|3d jackpot|^3d$',lines[j],re.I)),len(lines))
    amounts=money(lines[i:end]); out=[]
    if len(amounts)<want: return []
    top=[base[k] for k in ('first','second','third')] if base else []
    if len(top)==3:
        out.extend(row('jackpot1',list(p)) for p in itertools.permutations(top,2))
    out.extend(row(f'jackpot{i+1}',amount=a) for i,a in enumerate(amounts[:want]))
    return out


def groups(lines, n, width):
    """Check4D Lotto 5/6 publishes one ordered number, bonus and amount per group."""
    rows=[]; starts=[]
    for i in range(1,n+1):
        idx=heading(lines,rf'(?:group|jackpot)\s*{i}')
        if idx is None: return []
        starts.append(idx)
    if starts!=sorted(starts): return []
    for i,(start,end) in enumerate(zip(starts,starts[1:]+[len(lines)]),1):
        block=lines[start:end]
        # Jackpot label follows the numbers on this specific source. Use previous
        # amount boundary to recover the numbers immediately preceding each label.
        prior=lines[0:start] if i==1 else lines[starts[i-2]+1:start]
        raw=[]
        for s in reversed(prior):
            if MONEY.search(s): break
            raw.insert(0,s)
        vals=numbers(raw)
        if len(vals)==width+1 and all(len(x)==1 for x in vals[:-1]):
            base=''.join(vals[:-1]); bonus=vals[-1].zfill(2)
        else: return []
        amounts=money(block)
        if len(amounts)!=1 or not 1<=int(bonus)<=27: return []
        rows.append(row(f'group{i}',[base],[bonus],amounts[0]))
    return rows


def check_cards(raw, today):
    lines=lines_from_html(raw); out=[]
    basecards={r['id']:r for r in parse_cards(raw,today)}
    def add(pid, meta, rows, partial=False):
        r=record(pid,meta,rows,CHECK,partial)
        if r: out.append(r)
    def card(title): return dated_card(lines,title,today)
    def title_of(t): return t+r'(?:\s*[\u3400-\u9fff]+)?'
    # All games have their own date/draw header where available.
    for pid,cid,t in [('magnum_jackpot','magnum',r'Magnum\s+4D'),('toto_jackpot','toto',r'Sports\s*Toto\s+4D'),('dmc_13jp','dmc',r'Da\s*Ma\s*Cai\s+1\+3D'),('sabah_jackpot','sabah',r'Sabah\s+88\s+4D')]:
        meta=card(title_of(t)); base=basecards.get(cid)
        if meta:
            if base and any_date(base['drawDate']).isoformat()!=meta[0]: base=None
            add(pid,meta,jackpot_rows(meta[2],base),True)
            if cid=='dmc':
                j=next((i for i,s in enumerate(meta[2]) if re.match(r'^3D Jackpot(?: Prize)?$',s,re.I)),None)
                if j is not None and (a:=money(meta[2][j:j+4])):
                    add('dmc_3jp',meta,[row('jackpot',amount=a[0])],True)
            if cid=='sabah':
                sec=slice_between(meta[2],r'3D', [r'Sabah\s+88\s+Lotto.*'])
                add('sabah_3d',meta,three_rows(sec))
    meta=card(r'Sports\s*Toto\s+5D,?\s*6D,?\s*(?:&\s*)?Lotto(?:\s*[\u3400-\u9fff]+)?')
    if meta:
        body=meta[2]; headings=[r'5D',r'6D',r'Star\s+Toto\s+6/50',r'Power\s+Toto\s+6/55',r'Supreme\s+Toto\s+6/58',r'Da\s*Ma\s*Cai\s+3\+3D.*']
        add('toto_5d',meta,toto_5d(slice_between(body,headings[0],headings[1:])))
        add('toto_6d',meta,toto_6d(slice_between(body,headings[1],headings[2:])))
        for k,limit,bonus,j in [(2,50,True,2),(3,55,False,1),(4,58,False,1)]:
            rows=lotto_rows(slice_between(body,headings[k],headings[k+1:]),limit,bonus,j)
            add('toto_6'+str(limit),meta,rows,len(rows)<j+1)
    meta=card(title_of(r'Magnum\s+Life'))
    if meta:
        b=meta[2]; winning=numbers(slice_between(b,r'Winning Numbers',[r'Bonus Numbers'])); bonus=numbers(slice_between(b,r'Bonus Numbers',[r'Grand Prize']))
        if len(winning)==8 and len(bonus)==2 and len(set(map(int,winning+bonus)))==10 and all(1<=int(x)<=36 for x in winning+bonus):
            rows=[row('winning',[n.zfill(2) for n in winning],[n.zfill(2) for n in bonus])]
            for label,h in [('grand',r'Grand Prize'),('second',r'2nd Prize')]:
                sec=slice_between(b,h,[r'2nd Prize',r'Magnum Jackpot Gold.*'])
                m=re.search(r'RM\s*[\d,]+\s+every\s*day\s+for\s+\d+\s+(?:years|days)', ' '.join(sec), re.I)
                if m: rows.append(row(label,amount=m[0]))
            add('magnum_life',meta,rows,len(rows)!=3)
    meta=card(title_of(r'Magnum\s+(?:4D\s+)?Jackpot\s+Gold'))
    if meta:
        b=meta[2]; one=slice_between(b,r'Jackpot\s*1',[r'Jackpot\s*2']); two=slice_between(b,r'Jackpot\s*2',[r'3rd Prize']); vals=numbers(one)
        # Some publishers render the two golden digits as separate cells.
        if len(vals) in (7,8) and all(len(x)==1 for x in vals[:6]) and len(''.join(vals[6:]))<=2 and 0<=int(''.join(vals[6:]))<=19:
            winning=''.join(vals[:6]); rows=[row('winning',[winning],[''.join(vals[6:]).zfill(2)])]
            for label,sec in [('jackpot1',one),('jackpot2',two)]:
                if a:=money(sec): rows.append(row(label,amount=a[0]))
            add('magnum_gold',meta,rows,len(rows)!=3)
            # The operator defines mGold as a variation of the same six-digit draw.
            # No mGold jackpot amount is inferred from Jackpot Gold.
            add('magnum_mgold',meta,[row('first',[winning])],True)
    meta=card(title_of(r'Da\s*Ma\s*Cai\s+3\+3D'))
    if meta:
        b=meta[2]; special=slice_between(b,r'Special(?:\s+.*)?',[r'Consolation(?:\s+.*)?']); cons=slice_between(b,r'Consolation(?:\s+.*)?',[r'Magnum Life.*'])
        ix=next((i for i,s in enumerate(b) if re.match(r'^Special',s,re.I)),len(b)); parts=ord_segments(b[:ix]); rr=[]
        for i in range(1,4):
            sec=parts.get(i,[]); nv=numbers(sec,6)
            if not nv:
                v=numbers(sec,3)
                if len(v)==2: nv=[''.join(v)]
            animal=next((ZODIAC[s.lower()] for s in sec if s.lower() in ZODIAC),None)
            if len(nv)!=1 or not animal: break
            aa=money(sec); rr.append(row(LABELS[i-1],nv,[animal],aa[0] if aa else None))
        def sixvals(ls):
            ns=numbers(ls,6)
            if ns: return ns
            ns=numbers(ls,3)
            return [''.join(ns[i:i+2]) for i in range(0,len(ns),2)] if len(ns)==20 else []
        sp,co=sixvals(special),sixvals(cons)
        if len(rr)==3 and len(sp)==10 and len(co)==10: add('dmc_33d',meta,rr+[row('starter',sp),row('consolation',co)])
    meta=card(title_of(r'Sabah\s+88\s+Lotto'))
    if meta:
        b=meta[2]; hs=[r'Lotto\s+6/45',r'Lotto\s+6',r'Lotto\s+5',r'CAMBODIA.*']
        rr=lotto_rows(slice_between(b,hs[0],hs[1:]),45,True,2); add('sabah_lotto',meta,rr,len(rr)!=3)
        for pid,sec,n,w in [('sabah_lotto6',slice_between(b,hs[1],hs[2:]),5,5),('sabah_lotto5',slice_between(b,hs[2],hs[3:]),8,4)]:
            rr=groups(sec,n,w); add(pid,meta,rr,True)
    return out


def official_sg_toto(raw,today):
    lines=lines_from_html(raw)
    for i,s in enumerate(lines):
        if not (d:=any_date(s)) or d>today: continue
        m=DRAW.search(' '.join(lines[i:i+6]))
        if not m: continue
        end=next((j for j in range(i+1,len(lines)) if any_date(lines[j])),len(lines)); b=lines[i:end]
        n=numbers(slice_between(b,r'Winning Numbers',[r'Additional Number']))
        bonus=numbers(slice_between(b,r'Additional Number',[r'Group\s*1 Prize']))
        if len(n)!=6 or len(bonus)!=1 or len(set(map(int,n+bonus)))!=7 or not all(1<=int(x)<=49 for x in n+bonus): continue
        rr=[row('winning',[x.zfill(2) for x in n],[bonus[0].zfill(2)])]
        total=money(slice_between(b,r'Group\s*1 Prize',[r'Winning Shares',r'Prize Group']));
        if total: rr.append(row('total',amount=total[0]))
        joined=' '.join(b)
        for g in range(1,8):
            a=re.search(rf'\bGroup\s*{g}\s+(\$\s*[\d,]+)\s+([\d,]+)(?!\d)',joined,re.I)
            if a: rr.append(row(f'group{g}',amount=a[1],shares=a[2]))
        yield record('sg_toto',(d.isoformat(),m[1]),rr,SG_TOTO,len(rr)!=9)
        return


def big_sweep(raw,today):
    lines=lines_from_html(raw)
    for i,s in enumerate(lines):
        if not re.search(r'^Draw Date',s,re.I): continue
        d=any_date(' '.join(lines[i:i+4])); m=DRAW.search(' '.join(lines[i:i+10]))
        if not d or d>today or not m: continue
        end=next((j for j in range(i+1,len(lines)) if re.match(r'^Draw Date',lines[j],re.I)),len(lines)); b=lines[i:end]
        hs=[r'1st Prize',r'Special Prizes(?:.*)?',r'Lucky Prizes(?:.*)?',r'Consolation Prizes(?:.*)?',r'Next Draw.*']
        rr=[]
        for k,(label,count) in enumerate([('first',1),('special',5),('lucky',20),('consolation',0)]):
            sec=slice_between(b,hs[k],hs[k+1:]); n=numbers(sec,7)
            if (count and len(n)!=count) or not n or len(n)>150: break
            a=money(sec); rr.append(row(label,n,amount=a[0] if len(a)==1 else None))
        if len(rr)==4:
            yield record('big_sweep',(d.isoformat(),m[1]),rr,BIG,True)
            return


def official_sg_sweep(raw,today,source=SG_SWEEP):
    lines=lines_from_html(raw)
    for i,s in enumerate(lines):
        d=any_date(s)
        if not d or d>today: continue
        m=DRAW.search(' '.join(lines[i:i+5]))
        if not m: continue
        stop=next((j for j in range(i+1,len(lines)) if any_date(lines[j]) and DRAW.search(' '.join(lines[j:j+4]))),len(lines)); b=lines[i:stop]
        heads=[('first',r'1st Prize(?:\s*@.*)?',1),('second',r'2nd Prize(?:\s*@.*)?',1),('third',r'3rd Prize(?:\s*@.*)?',1),('jackpot',r'10 Jackpot Prizes(?:\s*@.*)?',10),('lucky',r'10 Lucky Prizes(?:\s*@.*)?',10),('gift',r'30 Gift Prizes(?:\s*@.*)?',30),('consolation',r'30 Consolation Prizes(?:\s*@.*)?',30),('participation',r'50 Participation Prizes(?:\s*@.*)?',50)]
        rr=[]
        for j,(label,pat,count) in enumerate(heads):
            ix=heading(b,pat)
            if ix is None: continue
            tails=[p for _,p,_ in heads[j+1:]]+[r'.*2D Delight Prizes.*']
            sec=slice_between(b,pat,tails); ns=[]; pending=None
            for line in sec:
                if re.fullmatch(r'\d{7}|\d{3}\s+\d{4}',line): ns.append(line.replace(' ',''));pending=None
                elif re.fullmatch(r'\d{3}',line): pending=line
                elif pending and re.fullmatch(r'\d{4}',line): ns.append(pending+line);pending=None
                else: pending=None
            if len(ns)!=count: continue
            a=money([b[ix]]+sec[:4]); rr.append(row(label,ns,amount=a[0] if a else None))
        if len(rr)>=3 and [r['label'] for r in rr[:3]]==LABELS[:3]:
            yield record('sg_sweep',(d.isoformat(),m[1]),rr,source,True)
            return


def official_sabah(raw,today):
    lines=lines_from_html(raw)
    for i,s in enumerate(lines):
        if not re.match(r'^Draw Date',s,re.I):continue
        hdr=' '.join(lines[i:i+10]);d=any_date(hdr);m=DRAW.search(hdr)
        if not d or d>today or not m:continue
        b=lines[i:];meta=(d.isoformat(),m[1]);h=[r'SABAH 3D',r'SABAH LOTTO',r'SABAH LOTTO 6',r'SABAH LOTTO 5',r'For results verification.*']
        sec=slice_between(b,h[0],h[1:]);ns=numbers(sec,3)
        if len(ns)==3:yield record('sabah_3d',meta,[row(label,[x]) for label,x in zip(LABELS,ns)],SABAH)
        rr=lotto_rows(slice_between(b,h[1],h[2:]),45,True,2)
        if rr:yield record('sabah_lotto',meta,rr,SABAH,len(rr)!=3)
        for pid,sec,n,w in [('sabah_lotto6',slice_between(b,h[2],h[3:]),5,5),('sabah_lotto5',slice_between(b,h[3],h[4:]),8,4)]:
            starts=[heading(sec,rf'Group\s*{k}') for k in range(1,n+1)];rr=[]
            if any(x is None for x in starts) or starts!=sorted(starts):continue
            for k,(begin,end) in enumerate(zip(starts,starts[1:]+[len(sec)]),1):
                group=sec[begin+1:end];j=heading(group,rf'Jackpot\s*{k}')
                if j is None:break
                ns=numbers(group[:j]);amount=money(group[j:]);
                if len(ns)!=w+1 or not all(len(x)==1 for x in ns[:w]) or len(amount)!=1 or not 1<=int(ns[-1])<=27:break
                rr.append(row(f'group{k}',[''.join(ns[:w])],[ns[-1].zfill(2)],amount[0]))
            if len(rr)==n:yield record(pid,meta,rr,SABAH,True)
        return


def toto_zodiac_past(raw,today):
    lines=lines_from_html(raw)
    for i,s in enumerate(lines):
        if not re.fullmatch(r'Sports Toto',s,re.I):continue
        near=' '.join(lines[i+1:i+10]);d=any_date(near);m=DRAW.search(near)
        if not d or d>today or not m:continue
        end=next((j for j in range(i+1,len(lines)) if re.fullmatch(r'Sports Toto|Magnum 4D|Da Ma Cai|Cash Sweep|Grand Dragon 4D|Sabah 88',lines[j],re.I)),len(lines));b=lines[i:end]
        z=heading(b,r'Zodiac result')
        if z is None:continue
        animal=next((ZODIAC[s.lower()] for s in b[z+1:z+5] if s.lower() in ZODIAC),None)
        top=ord_segments(b[:next((k for k,s in enumerate(b) if re.fullmatch(r'Special',s,re.I)),z)])
        ns=[numbers(top.get(k,[]),4) for k in range(1,4)]
        if not animal or any(len(x)!=1 for x in ns):continue
        yield record('toto_zodiac',(d.isoformat(),m[1]),[row(label,x) for label,x in zip(LABELS,ns)]+[row('zodiac',[animal])],TOTO_PAST,True)
        return


def toto_fireball_official(raw,today,base=None):
    lines=lines_from_html(raw);start=heading(lines,r'RECENT RESULTS')
    if start is None:return
    for i in range(start,len(lines)):
        if not re.match(r'^Draw Date',lines[i],re.I):continue
        hdr=' '.join(lines[i:i+8]);d=any_date(hdr);m=DRAW.search(hdr)
        if not d or d>today or not m:continue
        end=next((j for j in range(i+1,len(lines)) if re.match(r'^Draw Date',lines[j],re.I)),len(lines));b=lines[i:end]
        j=heading(b,r'TOTO 4D FIREBALL')
        if j is None:continue
        k=heading(b,r'Fireball',j+1)
        if k is None:continue
        ns=numbers(b[k+1:k+3],1)
        if len(ns)==1:
            r=record('toto_fireball',(d.isoformat(),m[1]),[row('fireball',ns)],SPORTS,True)
            if r:
                yield r;return


def toto_fireball_jom(raw,today,base):
    lines=lines_from_html(raw);i=heading(lines,r'Sports Toto Fireball')
    if i is None or not base:return []
    hdr=' '.join(lines[i+1:i+4]);d=any_date(hdr);m=re.search(r'#(\d+/\d{2,4})\b',hdr)
    if not d or d>today or d!=any_date(base['drawDate']) or not m or m[1]!=base['drawNo']:return []
    end=heading(lines,r'Sports Toto 5D',i+1) or len(lines);b=lines[i:end]
    j=heading(b,r'Fireball');k=next((k for k,s in enumerate(b) if re.match(r'First Prize',s,re.I)),None)
    if j is None or k is None:return []
    digit=numbers(b[j+1:k],1)
    if len(digit)!=1:return []
    # Confirm the first number in each prize row matches the independently verified 4D draw.
    for label,pat in [('first','First Prize'),('second','Second Prize'),('third','Third Prize')]:
        k=next((k for k,s in enumerate(b) if re.match(pat,s,re.I)),None)
        if k is None or numbers(b[k+1:k+6],4)[:1]!=[base[label]]:return []
    return [record('toto_fireball',(d.isoformat(),m[1]),[row('fireball',digit)],JOM,True)]


def published_stc_pairs(raw,today,base):
    lines=lines_from_html(raw);i=heading(lines,r'Latest Draw Results')
    if i is None or not base:return None
    d=next((any_date(s) for s in lines[i+1:i+6] if any_date(s)),None)
    if not d or d>today or any_date(base['drawDate'])!=d:return None
    j=heading(lines,r'4D Jackpot 2\s*[-–]\s*All Winning Pairs',i)
    if j is None:return None
    end=next((k for k in range(j+1,len(lines)) if re.match(r'^How To Play',lines[k],re.I)),len(lines))
    pairs=[]
    top={base[k] for k in ('first','second','third')};special=set(base['special'])
    for a,b in re.findall(r'(?<!\d)(\d{4})\s*\+\s*(\d{4})(?!\d)',' '.join(lines[j:end])):
        if a in top and b in special and [a,b] not in pairs:pairs.append([a,b])
    if len(pairs)!=30:return None
    return record('stc_jackpot',(d.isoformat(),base['drawNo']),[row('jackpot2',p) for p in pairs],STC,True)


def derive_3d_and_sarawak(basecards,today):
    result=[]
    for cid,pid,source in [('dmc','dmc_3d','Da Ma Cai 1+3D - derived 3D'),('cashsweep','sarawak_3d','https://cashsweep.com.my/our-games/how-to-play-3d')]:
        base=basecards.get(cid)
        if not base:continue
        d=any_date(base['drawDate']);nums=[base.get(k,'') for k in ('first','second','third')]
        if not d or d>today or not all(re.fullmatch(r'\d{4}',n) for n in nums):continue
        meta=(d.isoformat(),base['drawNo'])
        result.append(record(pid,meta,[row(label,[n[-3:]]) for label,n in zip(LABELS,nums)],source))
        if cid=='cashsweep':
            result.append(record('sarawak_jackpot',meta,[row('jackpot1',list(p)) for p in itertools.permutations(nums,2)],'https://www.cashsweep.com.my/results (same-draw 1+3D pairs; amount unavailable)',True))
    return result


def merge_extra(old,candidates,today):
    by={x['product_id']:x for x in old}; changed=[]
    for r in candidates:
        if not r or r['product_id'] not in CATALOG or not any_date(r['draw_date']) or any_date(r['draw_date'])>today: continue
        p=by.get(r['product_id'])
        if p and p['draw_date']>r['draw_date']: continue
        if p and p['draw_date']==r['draw_date']:
            # Never replace a complete result with a partial one or silently overwrite
            # a published same-draw record if the adapter disagrees.
            if p['rows']==r['rows'] or (not p.get('partial') and r.get('partial')): continue
            if not p.get('partial'): continue
            # Only a superset (or an explicitly complete record) may supplement partial data.
            if r.get('partial') and not all(x in r['rows'] for x in p['rows']): continue
        by[r['product_id']]=r;changed.append(r['product_id'])
    return list(by.values()),changed


def main():
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('--dry-run',action='store_true');args=ap.parse_args()
    path=Path('results.json');current=json.loads(path.read_text(encoding='utf-8'));today=datetime.now(MYT).date()
    adapters={CHECK:check_cards,SG_TOTO:official_sg_toto,SG_SWEEP:official_sg_sweep,BIG:big_sweep,SABAH:official_sabah,TOTO_PAST:toto_zodiac_past,SPORTS:toto_fireball_official,
              SG_SWEEP_ARCHIVE:lambda raw,today:official_sg_sweep(raw,today,SG_SWEEP_ARCHIVE),SG_SWEEP_ALT:lambda raw,today:official_sg_sweep(raw,today,SG_SWEEP_ALT)}
    basecards={x['id']:x for x in current.get('results',[])}
    adapters[JOM]=lambda raw,today:toto_fireball_jom(raw,today,basecards.get('toto'))
    candidates=derive_3d_and_sarawak(basecards,today); candidates=[r for r in candidates if r]
    adapters[STC]=lambda raw,today:[r for r in [published_stc_pairs(raw,today,basecards.get('stc'))] if r]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(fetch_html,u):u for u in adapters}
        for f in concurrent.futures.as_completed(futures):
            u=futures[f]
            try:
                raw=f.result();found=list(adapters[u](raw,today));candidates.extend(r for r in found if r)
                print(f'Extra source {u}: {len(found)} records')
                if args.dry_run and u==CHECK and not any(r and r['product_id']=='magnum_gold' for r in found):
                    card=dated_card(lines_from_html(raw),r'Magnum\s+(?:4D\s+)?Jackpot\s+Gold(?:\s*[\u3400-\u9fff]+)?',today)
                    print('Gold diagnostic:',repr(card[2][:40] if card else None))
                if args.dry_run and u==SG_SWEEP and not found:
                    ls=lines_from_html(raw);ii=next((i for i,s in enumerate(ls) if 'Draw No.' in s and any_date(s)),None)
                    print('Sweep diagnostic:',repr(ls[ii:ii+40] if ii is not None else ls[:40]))
            except Exception as e: print(f'::warning::Extra source {u}: {e}')
    # Prefer official sources for same date, then full records; all published data
    # stays attached to its independently observed date.
    official_hosts=('singaporepools.com.sg','diriwan88.com','sportstoto.com.my','stc4d.com')
    candidates.sort(key=lambda r:(r['product_id'],r['draw_date'],any(h in r['source'] for h in official_hosts),not r['partial']),reverse=True)
    for r in candidates:
        print(f"EXTRA {r['product_id']} {r['draw_date']} {r['draw_no']} rows={len(r['rows'])} partial={r['partial']}; first={r['rows'][0]}")
    merged,changed=merge_extra(current.get('additional_results',[]),candidates,today)
    print(f'Extra coverage {len(merged)}/{len(CATALOG)}; accepted {changed}')
    if not changed or args.dry_run:return
    current['additional_results']=merged
    # Feed timestamp reflects actual data change, never a mere check.
    current['updated_at']=datetime.now(MYT).strftime('%Y-%m-%d %H:%M')
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(current,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(path)


if __name__=='__main__':main()
