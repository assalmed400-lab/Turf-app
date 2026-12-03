import streamlit as st
import re
import pandas as pd

st.set_page_config(page_title="محلل RAS الذكي", page_icon="🏇", layout="centered")
st.title("🏇 محلل سباقات Racing and Sports (RAS)")
st.write("افتح تبويب **Neurals**، انسخ الصفحة كاملة (Select All + Copy) وألصقها هنا:")

raw_page_text = st.text_area("نص صفحة السباق (RAS):", height=160, placeholder="ألصق نص صفحة RAS هنا...")


def parse_second_table_stats(digits_str, expected_bp):
    bp_str = str(expected_bp)
    best_split = None

    def split_n_fields(s, n, max_val):
        res = []
        def backtrack(idx, current):
            if len(current) == n:
                if idx == len(s):
                    res.append(list(current))
                return
            rem_c = len(s) - idx
            rem_f = n - len(current)
            if rem_c < rem_f or rem_c > rem_f * 3:
                return
            for length in (2, 1, 3):
                if idx + length <= len(s):
                    chunk = s[idx:idx + length]
                    if length > 1 and chunk.startswith('0'):
                        continue
                    val = int(chunk)
                    if val <= max_val:
                        current.append(val)
                        backtrack(idx + length, current)
                        current.pop()
                        if len(res) >= 8:
                            return
        backtrack(0, [])
        return res

    for pos in range(4, len(digits_str) - 3):
        if digits_str[pos:pos + len(bp_str)] == bp_str:
            left_opts = split_n_fields(digits_str[:pos], 6, 120)
            right_opts = split_n_fields(digits_str[pos + len(bp_str):], 4, 999)
            if left_opts and right_opts:
                left_opts.sort(key=lambda x: (x[0] != 0, -x[3], -x[4]))
                best_split = (left_opts[0], right_opts[0])
                break

    if best_split:
        l, r = best_split
        return {'tim': l[3], 'jat': l[4], 'ajt': l[5], 'wet': r[0], 'crs': r[1]}
    return None


if st.button("🚀 تحليل وكسر ترتيب الموقع", use_container_width=True):
    if not raw_page_text.strip():
        st.warning("⚠️ المربع فارغ! ألصق نص صفحة السباق أولاً.")
    elif "$" not in raw_page_text:
        st.error("❌ لم يتم العثور على الأسعار ($). افتح تبويب Neurals قبل النسخ.")
    else:
        is_jump = any(k in raw_page_text.upper() for k in ["HDLE", "STPL", "CHSE", "HURDLE", "CHASE", "3800M", "3600M", "4000M"])
        first_table, _, second_table = raw_page_text.partition("Set Preference Scale")
        if "PRBP" in first_table:
            _, _, first_table = first_table.partition("PRBP")

        segments = first_table.split('$')
        ras_results = []

        if len(segments) > 1:
            m_first = re.search(
                r'(?P<tab>\d{1,2})(?P<names>[A-Z][A-Z\'\-\&\.\s]{2,120}?)(?P<wt>\d{2}\.\d)(?P<nr>\d{1,3}\.\d)$',
                segments[0].strip()
            )
            pending = m_first.groupdict() if m_first else None

            for idx in range(1, len(segments)):
                seg = segments[idx].strip()
                if idx < len(segments) - 1:
                    m_mid = re.match(
                        r'^(?P<pr>\d+\.\d)(?P<nums>\d+?)(?P<next_names>[A-Z][A-Z\'\-\&\.\s]{2,120}?)(?P<next_wt>\d{2}\.\d)(?P<next_nr>\d{1,3}\.\d)$',
                        seg
                    )
                    if m_mid and pending:
                        nums = m_mid.group('nums')
                        bp_val, next_tab = 1, 1
                        if len(nums) == 2:
                            bp_val, next_tab = int(nums[0]), int(nums[1])
                        elif len(nums) == 3:
                            if 1 <= int(nums[:2]) <= 20 and 1 <= int(nums[2]) <= 9:
                                bp_val, next_tab = int(nums[:2]), int(nums[2])
                            else:
                                bp_val, next_tab = int(nums[0]), int(nums[1:])
                        elif len(nums) >= 4:
                            bp_val, next_tab = int(nums[:2]), int(nums[2:4])

                        pending['pr'] = m_mid.group('pr')
                        pending['bp'] = bp_val
                        ras_results.append(pending)
                        pending = {
                            'tab': str(next_tab),
                            'names': m_mid.group('next_names'),
                            'wt': m_mid.group('next_wt'),
                            'nr': m_mid.group('next_nr')
                        }
                else:
                    m_last = re.match(r'^(?P<pr>\d+\.\d)(?P<bp>\d{1,2})', seg)
                    if m_last and pending:
                        pending['pr'] = m_last.group('pr')
                        pending['bp'] = int(m_last.group('bp'))
                        ras_results.append(pending)

        # تنظيف الجدول الثاني من أي مسافات أو أسطر فارغة لربط الأرقام بدقة
        sec_stats = {}
        clean_sec = re.sub(r'\s+', '', second_table) if second_table else ""
        if clean_sec and ras_results:
            for i, h in enumerate(ras_results):
                tab_s = str(int(h['tab']))
                nr_s = re.escape(h['nr'])
                if i + 1 < len(ras_results):
                    next_tab_s = str(int(ras_results[i + 1]['tab']))
                    pat = rf'(?<!\d){tab_s}[A-Z\'\-\&\.]+?{nr_s}(?P<digits>\d+?)(?={next_tab_s}[A-Z])'
                else:
                    pat = rf'(?<!\d){tab_s}[A-Z\'\-\&\.]+?{nr_s}(?P<digits>\d{{10,24}})'
                m_sec = re.search(pat, clean_sec)
                if m_sec:
                    parsed = parse_second_table_stats(m_sec.group('digits'), int(h['bp']))
                    if parsed:
                        sec_stats[int(h['tab'])] = parsed

        has_sec_data = any((s['tim'] > 0 or s['jat'] > 0) for s in sec_stats.values())

        if ras_results:
            if has_sec_data:
                st.success(f"✅ تم دمج الجدول الثاني بنجاح لـ {len(sec_stats)} خيول!")
            else:
                st.warning("⚠️ لم يظهر الجدول الثاني في النص المنسوخ (ربما انقطع عند النسخ)، تم التفعيل التلقائي لمعادلة كسر الترتيب من الجدول الأول.")

            final_ras = []
            max_nr = max(float(h['nr']) for h in ras_results) or 1.0
            min_nr = min(float(h['nr']) for h in ras_results) or 1.0
            max_tim = max((s['tim'] for s in sec_stats.values()), default=0) or 1
            max_jat = max((s['jat'] for s in sec_stats.values()), default=0) or 1

            for idx_pos, h in enumerate(ras_results):
                tab_num = int(h['tab'])
                if not (1 <= tab_num <= 24):
                    continue

                horse_name = h['names'].strip()[:16].strip()
                wt = float(h['wt'])
                nr_score = float(h['nr'])
                price = float(h['pr'])
                bp = int(h['bp'])

                st2 = sec_stats.get(tab_num, {'tim': 0, 'jat': 0, 'ajt': 0, 'wet': 0, 'crs': 0})
                tim, jat, ajt, wet, crs = st2['tim'], st2['jat'], st2['ajt'], st2['wet'], st2['crs']

                score = 0.0
                reasons = []

                if has_sec_data:
                    # معادلة الجدول الثاني المدمجة (كسر الترتيب عبر السرعة والفارس والمدرب)
                    if tim > 0:
                        score += (tim / max_tim) * 36
                        if tim >= 70:
                            reasons.append(f"⚡سرعة({tim})")
                    if jat > 0:
                        score += (jat / max_jat) * 25
                        if jat >= 70:
                            reasons.append(f"🏇فارس({jat})")
                    if ajt >= 15:
                        score += min(9, ajt / 3.5)
                        reasons.append(f"🤝مدرب({ajt})")
                    if wet >= 15:
                        score += 5
                        reasons.append(f"🌧️أرضية({wet})")
                    if crs >= 12:
                        score += 4
                    score += (nr_score / max_nr) * 16
                    if price >= 8.0 and (tim >= 60 or jat >= 70):
                        score += 14
                        reasons.append(f"💎كاسر(${price})")
                else:
                    # معادلة كسر الترتيب الذكية من الجدول الأول (فجوة السعر والوزن وتقارب NR)
                    nr_ratio = (nr_score - min_nr) / (max_nr - min_nr) if max_nr > min_nr else 0.5
                    score += nr_ratio * 28
                    if idx_pos >= 2 and price >= 7.0:
                        score += 18
                        reasons.append(f"💎قيمة(${price})")
                    if not is_jump and 1 <= bp <= 4:
                        score += 14
                        reasons.append(f"🚪بوابة({bp})")

                if (is_jump and wt <= 66.0) or (not is_jump and wt <= 56.0):
                    score += 7
                    reasons.append(f"⚖️خفيف({wt})")

                final_ras.append({
                    'رقم': f"#{tab_num}",
                    'الحصان': horse_name,
                    'التقييم': round(score, 1),
                    'TIM': tim,
                    'JAT': jat,
                    'AJT': ajt,
                    'NR': nr_score,
                    'السعر': f"${price}",
                    'مفاتيح_القوة': " + ".join(reasons) if reasons else "-"
                })

            df_ras = pd.DataFrame(final_ras).sort_values(by='التقييم', ascending=False)
            st.dataframe(df_ras, use_container_width=True, hide_index=True)

            top_ras = df_ras['رقم'].tolist()
            st.subheader("🎯 الخلاصة المقترحة (كسر الترتيب)")
            if len(top_ras) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_ras.pop(0)} و {top_ras.pop(0)}")
            if len(top_ras) >= 2:
                st.write(f"**المكملات (Trio / Quarté):** {top_ras.pop(0)} ، {top_ras.pop(0)}")
        else:
