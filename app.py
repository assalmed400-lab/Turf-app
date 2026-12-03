import streamlit as st
import re
import pandas as pd

st.set_page_config(page_title="كاسر الترتيب RAS", page_icon="🏇", layout="centered")
st.title("🏇 محلل RAS الذكي (كاسر الترتيب)")
raw = st.text_area("ألصق نص صفحة السباق (Neurals) هنا:", height=140)

if st.button("🚀 كشف الخيول كاسرة الترتيب", use_container_width=True) and "$" in raw:
    is_jump = any(k in raw.upper() for k in ["HDLE", "STPL", "CHSE", "3800M", "3600M", "4000M"])
    t1, _, _ = raw.partition("Set Preference Scale")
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

    if horses:
        avg_wt = sum(float(h['wt']) for h in horses) / len(horses)
        max_nr = max(float(h['nr']) for h in horses)
        min_nr = min(float(h['nr']) for h in horses)
        span_nr = (max_nr - min_nr) or 1.0
        rows = []

        for rank, h in enumerate(horses):
            tb, wt, nr, pr, bp = int(h['tab']), float(h['wt']), float(h['nr']), float(h['pr']), int(h['bp'])
            reasons = []
            # 1. قوة NR النسبية (مخففة إلى 30 نقطة لكسر هيمنة المرشح الأول)
            sc = ((nr - min_nr) / span_nr) * 30

            # 2. مكافأة الوزن الأخف من متوسط السباق
            wt_diff = avg_wt - wt
            if wt_diff >= 1.5:
                sc += min(18, wt_diff * 4.5)
                reasons.append(f"⚖️أخف بـ{round(wt_diff,1)}kg")

            # 3. صائد القيمة (خيول الوسط ذات السعر المرتفع والمؤشر المتقارب)
            if 2 <= rank <= 8 and pr >= 7.5:
                sc += 16
                reasons.append(f"💎قيمة(${pr})")
            elif rank == 1 and pr >= 5.0:
                sc += 10
                reasons.append("🔥منافس")

            # 4. ميزة البوابة في السباقات المسطحة فقط
            if not is_jump and 1 <= bp <= 4:
                sc += 12
                reasons.append(f"🚪بوابة({bp})")

            rows.append({
                'رقم': f"#{tb}", 'الحصان': h['nm'].strip()[:15],
                'التقييم': round(sc, 1), 'الوزن': wt, 'NR': nr, 'السعر': f"${pr}",
                'السبب': " + ".join(reasons) if reasons else "-"
            })

        df = pd.DataFrame(rows).sort_values(by='التقييم', ascending=False)
        st.dataframe(df, use_container_width=True, hide_index=True)
        top = df['رقم'].tolist()
        if len(top) >= 2: st.info(f"**الركيزة (Base):** {top[0]} و {top[1]}")
        if len(top) >= 4: st.write(f"**المكملات (Trio):** {top[2]} ، {top[3]}")
