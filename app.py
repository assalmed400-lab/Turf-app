import streamlit as st
import re
import pandas as pd

st.set_page_config(page_title="محلل RAS", page_icon="🏇", layout="centered")
st.title("🏇 محلل سباقات RAS (كاسر الترتيب)")
raw = st.text_area("ألصق نص صفحة RAS (Neurals) هنا:", height=150)

def get_sec_stats(digits, bp):
    bp_s = str(bp)
    for pos in range(4, len(digits) - 3):
        if digits[pos:pos + len(bp_s)] == bp_s:
            l_part, r_part = digits[:pos], digits[pos + len(bp_s):]
            def split_f(s, n, mx):
                out = []
                def bt(i, cur):
                    if len(cur) == n:
                        if i == len(s): out.append(list(cur))
                        return
                    for ln in (2, 1, 3, 4):
                        if i + ln <= len(s):
                            c = s[i:i+ln]
                            if (ln == 1 or c[0] != '0') and int(c) <= mx:
                                cur.append(int(c)); bt(i+ln, cur); cur.pop()
                                if len(out) >= 5: return
                bt(0, [])
                return out
            lo, ro = split_f(l_part, 6, 150), split_f(r_part, 4, 9999)
            if lo and ro:
                lo.sort(key=lambda x: (x[0] != 0, -x[3], -x[4]))
                return lo[0][3], lo[0][4], lo[0][5], ro[0][0], ro[0][1]
    return 0, 0, 0, 0, 0

if st.button("🚀 تحليل السباق", use_container_width=True) and "$" in raw:
    is_jump = any(k in raw.upper() for k in ["HDLE", "STPL", "CHSE", "3800M", "3600M", "4000M"])
    t1, has_pref, t2 = raw.partition("Set Preference Scale")
    if "PRBP" in t1: _, _, t1 = t1.partition("PRBP")
    segs = t1.split('$')
    horses = []
    m0 = re.search(r'(?P<tab>\d{1,2})(?P<nm>[A-Z][A-Z\'\-\&\.\s]{2,110}?)(?P<wt>\d{2}\.\d)(?P<nr>\d{1,3}\.\d)$', segs[0].strip())
    cur = m0.groupdict() if m0 else None
    for idx in range(1, len(segs)):
        s = segs[idx].strip()
        if idx < len(segs) - 1:
            mm = re.match(r'^(?P<pr>\d+\.\d)(?P<nums>\d+?)(?P<nnm>[A-Z][A-Z\'\-\&\.\s]{2,110}?)(?P<nwt>\d{2}\.\d)(?P<nnr>\d{1,3}\.\d)$', s)
            if mm and cur:
                ns = mm.group('nums')
                bp = int(ns[:2]) if len(ns) >= 3 and 1 <= int(ns[:2]) <= 20 and len(ns[2:]) in (1, 2) else int(ns[0])
                ntab = ns[len(str(bp)):]
                cur['pr'], cur['bp'] = mm.group('pr'), bp
                horses.append(cur)
                cur = {'tab': ntab, 'nm': mm.group('nnm'), 'wt': mm.group('nwt'), 'nr': mm.group('nnr')}
        else:
            ml = re.match(r'^(?P<pr>\d+\.\d)(?P<bp>\d{1,2})', s)
            if ml and cur:
                cur['pr'], cur['bp'] = ml.group('pr'), int(ml.group('bp'))
                horses.append(cur)

    c2 = re.sub(r'\s+', '', t2)
    rows = []
    max_nr = max((float(h['nr']) for h in horses), default=1.0)
    for i, h in enumerate(horses):
        tb, nr_s, bp, pr, wt = int(h['tab']), h['nr'], int(h['bp']), float(h['pr']), float(h['wt'])
        ntb = str(int(horses[i+1]['tab'])) if i + 1 < len(horses) else ""
        pat = rf'(?<!\d){tb}[A-Z\'\-\&\.]+?{re.escape(nr_s)}(?P<d>\d+?)(?={ntb}[A-Z])' if ntb else rf'(?<!\d){tb}[A-Z\'\-\&\.]+?{re.escape(nr_s)}(?P<d>\d{{10,26}})'
        ms = re.search(pat, c2)
        tim, jat, ajt, wet, crs = get_sec_stats(ms.group('d'), bp) if ms else (0, 0, 0, 0, 0)
        sc = (tim * 0.45) + (jat * 0.30) + (ajt * 0.25) + (wet * 0.3) + ((float(nr_s) / max_nr) * 18)
        if pr >= 8.0 and (tim >= 60 or jat >= 70): sc += 14
        if not is_jump and 1 <= bp <= 4: sc += 6
        if (is_jump and wt <= 66.0) or (not is_jump and wt <= 56.0): sc += 5
        rows.append({'رقم': f"#{tb}", 'الحصان': h['nm'].strip()[:15], 'التقييم': round(sc, 1), 'TIM': tim, 'JAT': jat, 'AJT': ajt, 'السعر': f"${pr}"})

    if rows:
        if any(r['TIM'] > 0 or r['JAT'] > 0 for r in rows):
            st.success("✅ تم دمج مؤشرات الجدول الثاني (TIM / JAT / AJT) بنجاح!")
        else:
            st.error("⚠️ تنبيه: الجدول الثاني لم يصل في النص المنسوخ (حافظة الهاتف قصّت آخر الصفحة)!")
        df = pd.DataFrame(rows).sort_values(by='التقييم', ascending=False)
        st.dataframe(df, use_container_width=True, hide_index=True)
        top = df['رقم'].tolist()
        if len(top) >= 2: st.info(f"**الركيزة (Base):** {top[0]} و {top[1]}")
        if len(top) >= 4: st.write(f"**المكملات (Trio):** {top[2]} ، {top[3]}")
