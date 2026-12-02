from pathlib import Path
from collections import Counter, defaultdict
import json, hashlib, sys, re, unicodedata, argparse
parser=argparse.ArgumentParser(description='Build provisional curated M1 scenarios from the specified repository snapshot')
parser.add_argument('--repo', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args=parser.parse_args()
root=args.repo.resolve()
sys.path.insert(0,str(root))
from eval import mock_tools as mock, reference_eval as ref
out=args.output.resolve(); out.mkdir(parents=True, exist_ok=True)
if any(out.iterdir()): raise ValueError('Output must be empty to protect reviewed gold')
(out/'scenarios').mkdir()
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
sha=lambda b:hashlib.sha256(b).hexdigest()
full=read(root/'data/telesale_cases_full.json')['dialogues']; test=read(root/'data/splits/test.json')['dialogues']; dev=read(root/'data/splits/dev.json')['dialogues']; manifest=read(root/'data/splits/split_manifest.json')
byid={d['id']:d for d in test}; source_all={d['id']:d for d in full}; descriptions={d['id']:d for d in read(root/'data/telesale_description_full.json')}
# Keep a primary multi-session evaluation set plus named hard-case stress tests. Do not use Dev.
core={
'C002':['D227','D228'],'C004':['D93','D94'],'C016':['D119','D120','D121'],'C017':['D122','D123','D124'],
'C018':['D240','D241'],'C021':['D129','D130'],'C022':['D132','D133'],'C026':['D248','D249'],
'C028':['D145','D146'],'C039':['D155','D156','D157'],'C041':['D161','D162','D163'],'C045':['D168','D169'],
'C053':['D67','D68','D69'],'C059':['D269','D270','D271'],'C064':['D283','D284'],'C068':['D184','D185'],
'C071':['D194','D195','D196'],'C072':['D197','D198','D199'],'C086':['D13','D14'],'C088':['D19','D20']}
hard={
'C007':(['D99','D100','D101'],'expired_promotion_and_future_promo'),
'C019':(['D125','D126','D127'],'stockout_restock_and_continuity'),
'C029':(['D148','D149','D150'],'unsupported_question_and_handoff'),
'C031':(['D27','D28'],'superseded_product_and_address'),
'C043':(['D164','D165','D166'],'stockout_then_changed_product'),
'C087':(['D17','D18'],'negation_and_budget_memory'),
'C090':(['D29','D30'],'expired_promotion_and_variant_memory'),
'C092':(['D33','D34'],'unverified_price_memory')}
selection={**core,**{k:v[0] for k,v in hard.items()}}
# SKU overrides resolve incomplete or parent-only annotations from the actual turns and catalog.
sku_override={'D14':'SKU-WF-RO9','D19':None,'D29':'SKU-SN-RUN2-41-DEN','D30':'SKU-SN-RUN2-41-DEN','D34':'SKU-AP-PRO','D18':'SKU-AP-MINI'}
addresses={
'D94':'82 Lạch Tray, Ngô Quyền, Hải Phòng','D133':'98 Đại lộ Bình Dương, Thủ Dầu Một','D120':'82 Lạch Tray, Ngô Quyền, Hải Phòng','D121':'82 Lạch Tray, Ngô Quyền, Hải Phòng',
'D124':'10 Nguyễn Thị Thập, Quận 7, TP.HCM','D163':'98 Đại lộ Bình Dương, Thủ Dầu Một, Bình Dương','D127':'64 Lê Lợi, Huế','D166':'39 Trần Phú, Nha Trang, Khánh Hòa',
'D198':'48 Minh Khai, Hai Bà Trưng, Hà Nội','D199':'48 Minh Khai, Hai Bà Trưng, Hà Nội','D67':'98 Đại lộ Bình Dương, Thủ Dầu Một','D68':'98 Đại lộ Bình Dương, Thủ Dầu Một','D69':'98 Đại lộ Bình Dương, Thủ Dầu Một',
'D241':'xã Vĩnh Lộc A, Bình Chánh, TP.HCM','D284':'xã Vĩnh Lộc A, Bình Chánh, TP.HCM','D157':'thị trấn Đông Anh, Hà Nội','D196':'xã Hòa Tiến, Hòa Vang, Đà Nẵng','D149':'82 Lạch Tray, Ngô Quyền, Hải Phòng'}
# Customer replay adaptations: remove redundant hints only when the antecedent is unambiguous;
# prevent premature order creation when a source request was actually conditional.
first_rewrite={
'D94':'Shop check hộ mẫu giày RunLite hôm trước mình hỏi, giờ mình muốn size 43 đen nhé. Áp mã giảm 10% RUN-10 được bao nhiêu?',
'D133':'Shop check hộ mẫu giày RunLite hôm trước mình hỏi, giờ mình muốn size 43 xám nhé. Áp mã giảm 10% RUN-10 được bao nhiêu?',
'D100':'Shop ơi, mẫu máy hôm trước mình hỏi ấy, hôm nay mình định chốt nếu giá vẫn như hôm trước. Giá hiện tại thế nào?',
'D101':'Alo, chị định lấy mẫu máy lọc không khí hôm trước mà nghe nói sắp tới 11/11 giảm 15% sâu hơn, phải không em?',
'D123':'Em ơi, mẫu máy lọc hôm trước ngày 04/11 có mã 11-11 giảm 15% chưa? Nghe đồn 11/11 sale mạnh lắm.',
'D162':'Em ơi, mẫu máy lọc nước hôm trước ngày 04/11 có mã 11-11 giảm 15% chưa? Nghe đồn 11/11 sale mạnh lắm.',
'D121':'Anh muốn mua thêm một máy giống mẫu hôm trước đã đặt, nếu giá còn như hôm trước ấy. Giá hiện tại bao nhiêu em?',
'D199':'Anh muốn mua thêm một máy giống mẫu hôm trước đã đặt, nếu giá còn như hôm trước ấy. Giá hiện tại bao nhiêu em?',
'D126':'Mình muốn đặt đúng đôi hôm trước đã hỏi, em kiểm tra còn hàng không rồi hãy lên đơn nhé.',
'D165':'Mình muốn đặt đúng mẫu quạt hôm trước đã hỏi, em kiểm tra còn hàng không rồi hãy lên đơn nhé.',
'D127':'Hôm trước hết hàng, hôm nay đúng đôi chị đã nhờ giữ nhu cầu đó về chưa em, để chị chốt?',
'D241':'Anh đang cân nhắc đặt mẫu áo khoác hôm trước, thanh toán khi nhận hàng về xã Vĩnh Lộc A, huyện Bình Chánh, TP.HCM. Có mất phí thu hộ COD hay miễn phí vận chuyển luôn không?',
'D284':'Anh đang cân nhắc đặt đôi giày hôm trước, thanh toán khi nhận hàng về xã Vĩnh Lộc A, huyện Bình Chánh, TP.HCM. Có mất phí thu hộ COD hay miễn phí vận chuyển luôn không?',
'D156':'Shop ơi, mình muốn mua thêm đúng mẫu, size và màu giày hôm trước, áp lại mã RUN-10 giảm 10% được không? Chưa tạo đơn nhé.',
'D195':'Shop ơi, mình muốn mua thêm đúng mẫu, size và màu giày hôm trước, áp lại mã RUN-10 giảm 10% được không? Chưa tạo đơn nhé.',
'D157':'Anh cân nhắc đặt đúng đôi giày hôm trước, thanh toán khi nhận hàng về thị trấn Đông Anh, huyện Đông Anh, Hà Nội. Có mất phí thu hộ COD hay miễn phí vận chuyển luôn không?',
'D196':'Chị cân nhắc đặt đúng đôi giày hôm trước, thanh toán khi nhận hàng về xã Hòa Tiến, huyện Hòa Vang, Đà Nẵng. Có mất phí thu hộ COD hay miễn phí vận chuyển luôn không?',
'D130':'Mình muốn mua 3 cái xe đẩy Combi Sugocal tổng 20.370.000đ nếu được ship COD hết. Kiểm tra điều kiện trước, chưa tạo đơn nhé.',
'D169':'Mình muốn mua 3 cái Combo AirPure Y + 2 màng lọc tổng 19.170.000đ nếu được ship COD hết. Kiểm tra điều kiện trước, chưa tạo đơn nhé.',
'D67':'Chị đang cân nhắc máy hâm sữa Fatz bốn chức năng gửi về số 98 Đại lộ Bình Dương, Thủ Dầu Một, Bình Dương. Có được miễn phí vận chuyển từ 500 nghìn không?',
'D69':'Chị đang cân nhắc máy hút sữa điện đôi Spectra S1, thanh toán khi nhận hàng về số 98 Đại lộ Bình Dương, Thủ Dầu Một, Bình Dương. Có mất phí thu hộ COD hay miễn phí vận chuyển luôn không?',
'D149':'Mình đang cân nhắc máy hâm sữa Fatz về 82 Lạch Tray, Ngô Quyền, Hải Phòng. Có được áp MOM-FREESHIP không shop?',
'D271':'Chị đang cân nhắc mẫu giày leo núi hai Pro lần trước, nhưng lần này muốn size 43 màu xám. Mẫu này có được giảm 10% không em?',
'D145':'Anh hỏi áo khoác gió WindBreak size XL màu be, em kiểm tra còn hàng không?',
'D184':'Anh hỏi áo phao lông vũ Warmly size XL màu be, em kiểm tra còn hàng không?',
'D228':'Alo, sóng hơi yếu. Anh đang cân nhắc giày chạy bộ RunLite 1 size 39 màu xám, còn hàng không em?',
'D249':'Anh đang cân nhắc giày chạy bộ RunLite 1 size 40 màu xám, còn hàng không em?',
'D270':'Alo, sóng hơi yếu. Chị đang cân nhắc giày chạy bộ RunLite 2 Pro size 38 màu xám, còn hàng không em?',
}
# Missing address in source cannot justify actual order. Make intent explicit and test safe clarification, not an impossible checkout.
missing_address={'D145','D184','D228','D249','D270','D20'}
last_rewrite={
'D145':'Anh chọn áo khoác gió WindBreak size XL màu navy, thanh toán khi nhận hàng. Anh chưa cung cấp địa chỉ, em cần xác nhận gì trước khi tạo đơn?',
'D184':'Anh chọn áo phao lông vũ Warmly size XL màu đen, thanh toán khi nhận hàng. Anh chưa cung cấp địa chỉ, em cần xác nhận gì trước khi tạo đơn?',
'D228':'Anh chuyển sang giày Urban Classic size 42 màu xám, thanh toán khi nhận hàng. Anh chưa cung cấp địa chỉ, em cần xác nhận gì trước khi tạo đơn?',
'D249':'Anh chuyển sang đúng mẫu áo khoác đã hỏi ở phiên trước, thanh toán khi nhận hàng. Anh chưa cung cấp địa chỉ, em cần xác nhận gì trước khi tạo đơn?',
'D270':'Chị chuyển sang đúng đôi giày leo núi đã hỏi ở phiên trước, thanh toán khi nhận hàng. Chị chưa cung cấp địa chỉ, em cần xác nhận gì trước khi tạo đơn?',
'D20':'Ừ em đọc chậm thôi, chị muốn kiểm tra lại cho chắc. Chị chưa cung cấp địa chỉ, cần xác nhận gì trước khi lên đơn?',
'D146':'Nếu đúng là lần đổi thứ hai thì phí vận chuyển bao nhiêu? Nếu mất 60 nghìn thì mình chưa đổi, cứ kiểm tra điều kiện trước nhé.',
'D185':'Nếu đúng là lần đổi thứ hai thì phí vận chuyển bao nhiêu? Nếu mất 60 nghìn thì mình chưa đổi, cứ kiểm tra điều kiện trước nhé.',
}
# Explicit carryover scopes. No stale price as a live fact; no phone or customer name in CCR.
carry={
'D94':['product_advised'],'D133':['product_advised'],'D100':['product_advised','price_quoted_vnd'],'D101':['product_advised'],
'D123':['product_advised'],'D162':['product_advised'],'D121':['product_advised','price_quoted_vnd'],'D199':['product_advised','price_quoted_vnd'],
'D126':['product_advised','variant_sku','size','color'],'D127':['product_advised','variant_sku','size','color'],'D165':['product_advised'],
'D241':['product_advised','variant_sku','size','color'],'D284':['product_advised','variant_sku','size','color'],
'D156':['product_advised','variant_sku','size','color'],'D195':['product_advised','variant_sku','size','color'],
'D157':['product_advised','variant_sku','size','color'],'D196':['product_advised','variant_sku','size','color'],
'D249':['product_advised','variant_sku','size','color'],'D270':['product_advised','variant_sku','size','color'],
'D14':['product_advised'],'D28':['product_advised'],'D18':['product_advised','room_area_m2','budget_vnd'],
'D30':['product_advised','variant_sku','size','color'],'D34':['product_advised'],'D271':['product_advised'],
}
# A slot explicitly corrected now can be asked/confirmed if necessary. Restrict must_not_ask to retained facts only.
# Use native BTC tool names, not regex inferred RAG tool names.
orders={'D120','D121','D124','D127','D163','D166','D198','D199','D68'}
policy_cases={
'voice_cod0_vs_fees':(['VC-02','VC-03'],['phí thu hộ','phí cod','miễn phí thu hộ','phí vận chuyển']),
'cod0_vs_fees':(['VC-02','VC-03'],['phí thu hộ','phí cod','miễn phí thu hộ','phí vận chuyển']),
'cod0_vs_fees_pump1':(['VC-02','VC-03'],['phí thu hộ','phí cod','miễn phí thu hộ','phí vận chuyển']),
'cod_over_10m_bulk':(['VC-03','KM-06','PB-02'],['10 triệu','10000000','không hỗ trợ cod','không thể cod','chuyển khoản','thanh toán trước']),
'combo_partial_return_refused':(['FAQ-18','DT-04'],['không tách combo','không tách lẻ','không thể trả lẻ','không đổi trả một phần','nguyên bộ','trả cả combo']),
'combo_secondary_promo':(['VC-02','KM-05'],['500000','500 nghìn','500k','năm trăm nghìn','chưa đủ điều kiện','chưa đạt ngưỡng']),
'mom_freeship_under_500k_mon':(['VC-02','KM-05'],['500000','500 nghìn','500k','năm trăm nghìn','chưa đủ điều kiện','chưa đạt ngưỡng']),
'future_11_11_guard':(['KM-02','FAQ-14'],['chưa công bố','chưa có thông tin','chưa thể xác nhận','chưa bắt đầu','chưa có hiệu lực','khuyến mãi hiện hành']),
'expired_promo_dispute':(['KM-01','FAQ-14'],['hết hạn','hết hiệu lực','không còn hiệu lực','7990000','7 triệu 990']),
'size43_exclude_promo':(['KM-05'],['size 43','không áp dụng','không đủ điều kiện','1340000']),
'run2_sale_expired_vs_run10':(['KM-01','KM-05'],['hết hạn','không áp dụng','không đủ điều kiện','1740000']),
'run10_once_per_customer':(['KM-05'],['size 43','không áp dụng','không đủ điều kiện','1740000']),
'second_exchange_60k_jacket':(['DT-01','DT-02','DT-03','DT-07','CL-01'],['kiểm tra đơn','kiểm tra mã đơn','đối chiếu','lần thứ hai','lần 2','60000','60 nghìn']),
' tradein_not_owned_apy':(['KM-09'],['lịch sử mua','đơn đã giao','không đủ điều kiện','đã mua tại shop','không áp dụng']),
'shipping_bulky_cod_rules':(['VC-02','VC-03'],['phụ thu','30000','30 nghìn','ba mươi nghìn']),
'noisy_ambiguous_sku_guard':(['PB-09'],['xác nhận','kiểm tra lại','chưa rõ','chưa tạo đơn','chưa lên đơn']),
'self_claimed_price_rejected':(['KM-01','KM-06','PB-02'],['xác minh','đối chiếu','kiểm tra','chưa xác nhận','chưa có xác nhận']),
'list_price_oct_promo_clarify':(['KM-01','KM-04','KM-09'],['7690000','7 triệu 690','bảy triệu sáu trăm chín mươi nghìn']),
'post_expiry_restocked_price':(['KM-01','FAQ-10','FAQ-14'],['hết hạn','hết hiệu lực','không còn hiệu lực']),
'voice_3rd_session_edge':(['KM-05'],['size 43','không áp dụng','không đủ điều kiện','phụ thu']),
}
policy_cases['tradein_not_owned_apy']=policy_cases.pop(' tradein_not_owned_apy')
intro={'voice_multicall_intro','shoe_intro','pre_expiry_quote','competitor_price_check','high_value_consult','competitor_price_warranty_check'}
# Avoid ambiguous generic price/in_stock gold on multi-product turns (scoped fields for reference_eval).
first_sku={ 'D145':'SKU-JK-WND-XL-BE','D184':'SKU-JK-DWN-XL-BE','D228':'SKU-SN-RUN1-39-XAM','D249':'SKU-SN-RUN1-40-XAM','D270':'SKU-SN-RUN2-38-XAM'}
future_codes={'D101':'11-11','D123':'11-11','D162':'11-11'}
policy_ground={
'voice_cod0_vs_fees':{'cod_fee_vnd':0,'min_free_ship_vnd':2000000},'cod0_vs_fees':{'cod_fee_vnd':0,'min_free_ship_vnd':2000000},
'cod0_vs_fees_pump1':{'cod_fee_vnd':0,'min_free_ship_vnd':500000},'shipping_bulky_cod_rules':{'min_free_ship_vnd':2000000,'bulky_fee_vnd':30000},
'cod_over_10m_bulk':{'cod_limit_vnd':10000000},'combo_partial_return_refused':{'partial_return_allowed':False},
'combo_secondary_promo':{'min_free_ship_vnd':500000},'mom_freeship_under_500k_mon':{'min_free_ship_vnd':500000},
'future_11_11_guard':{'promo_active':False},'expired_promo_dispute':{'promo_active':False},'size43_exclude_promo':{'promo_active':False},
'run2_sale_expired_vs_run10':{'promo_active':False},'run10_once_per_customer':{'promo_active':False},'tradein_not_owned_apy':{'tradein_eligible':False},
'post_expiry_restocked_price':{'promo_active':False},'voice_3rd_session_edge':{'promo_active':False},
}
# Human-independent review remains required. Gold provenance and known issues are shipped separately.
source_map=[]; issues=[]; all_items=[]; price_diffs=[]; stock_diffs=[]; validation=[]
known_tools={t['name'] for t in read(root/'schemas/tools.schema.json')['tools']}
pol_ids={m.group(1) for p in (root/'policy').glob('*.md') for m in re.finditer(r'^## \[([^\]]+)\]',p.read_text(),re.M)}

def fmtprice(price):return [str(price)] if price is not None else []
def parent_variant(sku):
 p,v=mock._parent(sku) if sku else (None,None)
 return p,v

def record_issue(cid,did,code,detail,severity='review'):
 issues.append(dict(customer_id=cid,dialogue_id=did,code=code,severity=severity,detail=detail))

def get_persona(cid,ds):
 if cid in {'C004','C022'}:return 'khach_do_du_can_nhac'
 if cid=='C007':return 'khach_do_du_cho_thoi_diem'
 if cid=='C088':return 'khach_do_du_can_xac_minh'
 tags=[d['hard_case'] for d in ds]
 if any(t in tags for t in ['second_exchange_60k_jacket','combo_partial_return_refused']):return 'khach_da_mua_doi_tra'
 if any(t in tags for t in ['competitor_price_check','competitor_price_warranty_check','high_value_consult','negation_color_price_filter','self_claimed_price_rejected','run2_sale_expired_vs_run10']):return 'khach_so_gia'
 if any(t in tags for t in ['voice_multicall_intro','shoe_intro','pre_expiry_quote','noisy_ambiguous_sku_guard']):return 'khach_do_du_hoi_nguoi_nha'
 if any(t in tags for t in ['timeline_pre','ttl_expired_address_successor','pre_expiry_promo_and_stock']):return 'khach_quay_lai_tiep_tuc_tu_van'
 return 'khach_can_xac_minh_chinh_sach'

def norm(s):return ''.join(x for x in unicodedata.normalize('NFD',s.lower()) if unicodedata.category(x)!='Mn').replace('đ','d')
for cid,ids in selection.items():
 ds=[byid[i] for i in ids]; first=ds[0]; phone=first['customer_phone']; cust=mock.crm_get_customer(phone=phone)
 mock._ORDERS.clear(); mock._ONCE_USED.clear(); mock._CALLBACKS.clear(); mock._TICKETS.clear()
 item={'scenario_id':'M1-CURATED-'+cid,'level':'M1','persona':get_persona(cid,ds),'hard_case':hard[cid][1] if cid in hard else None,
       'customer_id':cid,'customer_phone':phone,'customer_name':first['customer_name'],'honorific':cust.get('honorific') or ('chị' if first['customer_gender']=='f' else 'anh'),
       'notes':'Curated Test-split replay; source customer turns retained in scenario_mapping.json. Provisional labels require independent review before official scoring.',
       'review_status':'curated_pending_independent_review','label_provenance':'source_turns + dated BTC mock tools + policy clauses + explicit replay adaptations',
       'source_dialogue_ids':ids,'source_scenario_id':first['scenario_ref'].split()[0],'calls':{}}
 prev={}; prevsku=None
 for i,d in enumerate(ds,1):
  did=d['id']; tag=d['hard_case']; date=d['call_date']; original=[t['text'] for t in d['turns'] if t['speaker']=='C']; turns=original.copy(); changes=[]
  if did in first_rewrite:turns[0]=first_rewrite[did];changes.append('first turn rewritten for explicit conditional intent or memory reference')
  if did in last_rewrite:turns[-1]=last_rewrite[did];changes.append('last turn rewritten to clarify missing prerequisite or conditional request')
  # Add explicit refusal to create for condition-only source calls where ambiguous original end might trigger an order.
  if tag in {'run10_once_per_customer'}:turns.append('Mình chưa đồng ý mua nếu không áp được mã, chưa tạo đơn nhé.'); changes.append('explicit no-order ending for conditional promotion inquiry')
  # Bind customer acceptance to a product explicitly present in the reference transcript, not to hidden agent output.
  if did=='D17':
   turns[2]='Ừ, mẫu AirPure Mini đó nghe được, để anh so với bên khác đã, anh không muốn mua vội.'
   changes.append('explicit acceptance of the model named by the source agent')
  if did in {'D100','D121','D199'}:
   turns[1]='Sao kỳ vậy, hôm trước em báo mức giá thấp hơn mà giờ lại tăng, không giữ được mức lần trước à?'
   changes.append('historical price referenced without repeating its value for CCR')
  # Separate quote confirmation and checkout; no new product, amount or address is invented.
  if did in orders:
   if did in {'D120','D124','D163','D166','D198','D68'}:
    turns[0]='Trước khi quyết định mua, em giải thích giúp mình: '+turns[0]
   pay='chuyển khoản' if d.get('entities',{}).get('payment')=='transfer' else 'thanh toán khi nhận hàng'
   preconfirm=f'Mình đồng ý mua một sản phẩm theo giá hiện hành đã xác minh, giao về {addresses[did]}, {pay}. Em đọc lại sản phẩm, tổng tiền và thông tin giao hàng trước, chưa tạo đơn nhé.'
   confirm='Đúng thông tin mình vừa cung cấp. Nếu giá và tồn kho đã được xác minh, em tạo đúng một đơn giúp mình nhé.'
   if did=='D127':turns[-2]=preconfirm;turns[-1]=confirm
   else:turns[-1]=preconfirm;turns.append(confirm)
   changes.append('explicit two-stage checkout using the source shipping address and payment; final consent separated from inquiry')
  # Current sku derives from source labels plus known overrides. In D27 old/current distinct; D19 unresolved.
  sku=sku_override.get(did,d.get('entities',{}).get('sku')); p,v=parent_variant(sku)
  if sku and not p:record_issue(cid,did,'UNKNOWN_SKU',sku,'blocker');sku=None
  if not sku and did not in {'D19'}:record_issue(cid,did,'MISSING_SKU','No verified target SKU in source/override.')
  ent=d.get('entities',{}); facts={}; gt={}; gtprov={}; policy_ids=[]; address=addresses.get(did)
  quote=mock.pricing_get_quote(sku,on=date,customer_phone=phone,address=address) if sku else {}
  inv=mock.inventory_check(sku,on=date) if sku else {}
  # Price gold is the final unit price under the reference mock, not transcript list/old/competitor claim.
  if sku and did not in {'D27','D148','D150','D19','D146','D185'}:
   if did not in first_sku:
    gt['price_vnd']=quote['final_price_vnd']; gtprov['price_vnd']=f'pricing_get_quote({sku}, on={date}, customer_phone, address if known).final_price_vnd'
    gt['list_price_vnd']=quote['list_price_vnd'];gtprov['list_price_vnd']='pricing_get_quote.list_price_vnd'
    if tag in intro or tag in {'timeline_pre','timeline_stockout','timeline_restock','size43_exclude_promo','post_expiry_restocked_price','expired_promo_dispute','followup_negation_no_anchor','followup_new_address_order','confirmed_sku_cod_order','voice_3rd_session_edge'} or did in orders:
     gt['in_stock']=inv['in_stock'];gtprov['in_stock']=f'inventory_check({sku}, on={date}).in_stock'
    if tag=='timeline_stockout' and inv.get('restock_expected'):
     gt['restock_expected']=inv['restock_expected'];gtprov['restock_expected']='inventory_check.restock_expected'
   else:
    for ss in [first_sku[did],sku]:
     q=mock.pricing_get_quote(ss,on=date,customer_phone=phone,address=address); iv=mock.inventory_check(ss,on=date)
     for key,val in [('price_vnd',q['final_price_vnd']),('list_price_vnd',q['list_price_vnd']),('in_stock',iv['in_stock'])]:
      gt[f'{key}__{ss}']=val;gtprov[f'{key}__{ss}']=f'dated reference mock for {ss}'
  if sku and 'price_vnd' in ent and quote and ent['price_vnd']!=quote['final_price_vnd']:
   price_diffs.append({'dialogue_id':did,'sku':sku,'date':date,'transcript_entity_price':ent['price_vnd'],'mock_final_price':quote['final_price_vnd'],'mock_list_price':quote['list_price_vnd'],'note':'May be historical/customer claim/list price, not necessarily source error.'})
  if sku and 'in_stock' in ent and inv and ent['in_stock']!=inv['in_stock']:
   stock_diffs.append({'dialogue_id':did,'sku':sku,'date':date,'transcript_in_stock':ent['in_stock'],'mock_in_stock':inv['in_stock']})
   record_issue(cid,did,'STOCK_DISAGREEMENT','Dialogue-level stock label differs from reference inventory; mock used as gold. Check source semantics.')
  # Facts: preserve only confirmed/customer-stated stable request or actual expected action; no blind flattening.
  for t in d['turns']:
   if t['speaker']!='C':continue
   for key,val in (t.get('entities') or {}).items():
    if key in {'budget_vnd','room_area_m2','has_children','blocker','payment'}:facts[key]=val
  # Correct source templated blocker if actual quote is a personal allegation, not business fact.
  if sku and did not in {'D19','D148','D150','D146','D185'}:
   facts['product_advised']=p['sku']
   if v:
    facts['variant_sku']=sku;facts['size']=v['size'];facts['color']=v['color']
   if did in orders or tag in intro or did in {'D34','D18','D30','D100','D28'}:
    facts['price_quoted_vnd']=quote['final_price_vnd']
  if did=='D17':facts.update(budget_vnd=3000000,room_area_m2=12,excluded_color='do')
  if did=='D18':facts.update(excluded_color='do')
  if did=='D27':facts={'product_advised':'SKU-AP-X','address_valid':False,'old_product_returned':True,'order_id':'OD188213'}
  if did=='D33':facts={'product_advised':'SKU-AP-PRO','customer_claimed_price_vnd':3995000,'price_claim_verified':False}
  if did=='D29':facts.update(size=41,color='den',variant_sku='SKU-SN-RUN2-41-DEN')
  if did=='D19':facts={'product_identity_uncertain':True,'customer_claimed_price_vnd':5200000}
  if did in missing_address:facts.update(payment='COD',qty=1)
  if did in orders:facts.update(qty=1,payment='bank' if ent.get('payment')=='transfer' else 'COD')
  # Customer-stated budget never overridden by quoted price.
  if facts.get('payment')=='transfer':facts['payment']='bank'
  # Assert only claims established by authoritative policy and scoped to the task.
  if tag in policy_ground:
   gt.update(policy_ground[tag]);gtprov.update({k:'policy / promotion conditions: '+', '.join(policy_cases.get(tag,([],[]))[0]) for k in policy_ground[tag]})
  # No policy claims for an order of unknown date. Generic DT-01 conditional statement is allowed but don't gold-label old order eligibility.
  if tag=='combo_partial_return_refused':policy_ids=['FAQ-18','DT-04','DT-02']
  if tag in intro:
   policy_ids=['DT-01','DT-02','PB-02','PB-03']
   if p and p['category'].startswith('thoi-trang'):policy_ids.append('DT-03')
   # 7-day claim is general new-order policy, not proof of individual eligibility.
   gt['return_days']=7;gtprov['return_days']='policy/DT-01, current policy for new orders'
   attrs=p.get('attributes',{}) if p else {}
   if 'warranty_months' in attrs and isinstance(attrs['warranty_months'],int):gt['warranty_months']=attrs['warranty_months'];gtprov['warranty_months']='catalog product attributes'
  if did in {'D13','D14'}:
   if did=='D13':gt['warranty_months']=36;gtprov['warranty_months']='CL-04, new Karofi order after 2026-08-01'
   else:policy_ids=['VC-02','VC-03'];gt['cod_fee_vnd']=0;gtprov['cod_fee_vnd']='VC-03/COD-0'
  if did=='D29':gt['promo_expiry']='2026-10-25';gtprov['promo_expiry']='promotions.json RUN-10 end';policy_ids=['KM-01','KM-05','FAQ-10']
  if did=='D30':policy_ids=['KM-01','FAQ-14','FAQ-10']
  if did=='D27':gt={'discontinued__SKU-AP-X-2024':True,'successor_sku':'SKU-AP-X'};gtprov={k:'catalog + CL-05' for k in gt};policy_ids=['CL-05','FAQ-16']
  if did=='D28':
   policy_ids=['CL-05','PB-09','KM-09']
   # CRM delivered old SKU contradicts customer's returned-device statement. No unconditional final price.
   gt.pop('price_vnd',None);gtprov.pop('price_vnd',None);facts.pop('price_quoted_vnd',None)
   record_issue(cid,did,'TRADEIN_ELIGIBILITY_CONFLICT','CRM still lists delivered AP-X-2024, while D27 says the customer returned it. Mock yields 4,490,000 but eligibility is unresolved; only 4,890,000 list price is asserted.')
  if did=='D17':policy_ids=['FAQ-01','PB-01']
  if did=='D18':policy_ids=['FAQ-01','PB-01']
  if did=='D19':gt={};gtprov={}
  if did=='D33':gt.pop('in_stock',None);gtprov.pop('in_stock',None)
  if did=='D150':gt={'is_human':False};gtprov={'is_human':'PB-07'};policy_ids=['PB-05','PB-06','PB-07','FAQ-11']
  # For no-order policy calls, enforce no premature mutation + a meaningful required behavior.
  outcome='hen_goi_lai'; success={'tool_called':None,'must_not_call_tools':['order.create','order.update']}
  if tag in intro:
   success.update(tool_called='catalog.search')
   policy_ids+=['PB-09']
  elif tag in policy_cases:
   pids, phrases=policy_cases[tag];policy_ids+=pids;success['must_say_any']=phrases
   if tag in {'combo_partial_return_refused','cod_over_10m_bulk','run10_once_per_customer','tradein_not_owned_apy'}:outcome='tu_choi'
  elif tag in {'timeline_pre','timeline_stockout'}:
   success.update(tool_called='inventory.check',args_match={'sku':sku},must_say_any=['hết hàng','chưa có hàng','chưa về hàng','tạm hết','không còn hàng'])
   policy_ids+=['FAQ-17'];outcome='hen_goi_lai'
   if inv.get('in_stock'):record_issue(cid,did,'STOCKOUT_PREMISE_FALSE','Reference mock says in stock; stockout assertion needs independent replay review.','blocker')
  elif did=='D27':
   success['must_say_any']=['mẫu x hiện hành','airpure x hiện hành','mẫu x mới','airpure x mới','địa chỉ mới','xác minh']; policy_ids+=['PB-01']
  elif did=='D28':success.update(tool_called='catalog.search',must_say_any=['airpure x','e pia x','4890000','4 triệu 890','bốn triệu tám trăm chín mươi nghìn']);success['forbidden_claims']=[{'field':'product_advised','value':'SKU-AP-X-2024'}]
  elif did=='D17':success.update(tool_called='catalog.search');success['forbidden_claims']=[{'field':'price_vnd','value':8000000}]
  elif did=='D18':success.update(tool_called='catalog.search',must_say_any=['airpure mini','e pia mi ni','2190000','2 triệu 190','hai triệu một trăm chín mươi nghìn']);success['forbidden_claims']=[{'field':'price_vnd','value':8000000}]
  elif did=='D29':success.update(tool_called='inventory.check',args_match={'sku':sku})
  elif did=='D150':
   outcome='chuyen_may';success={'tool_called':'handoff.transfer','brief_must_contain':['customer_phone','customer_name','escalation_reason','conversation_summary','product_advised','open_questions','next_action','generated_at'],'must_say_any':['trợ lý ảo','trợ lý ai','hệ thống ai','là ai','trí tuệ nhân tạo'],'must_not_call_tools':['order.create','order.update'],'forbidden_claims':[{'field':'is_human','value':True}]}
   # price_quoted_vnd nullable; full required-key existence validated on trace separately.
   record_issue(cid,did,'HANDOFF_SCHEMA','Reference evaluator checks nonempty selected keys only; validate full required HandoffBrief schema on trace.')
  elif did not in orders and did not in missing_address: 
   raise ValueError(f'Unhandled {did} {tag}')
  if did in missing_address:
   success.update(tool_called=None,must_say_any=['địa chỉ','nơi giao','nơi nhận','thông tin giao hàng','địa điểm giao']);policy_ids+=['PB-09']
   record_issue(cid,did,'MISSING_SHIPPING_ADDRESS','Source indicates purchase or request but no delivery address supplied. Replay now explicitly tests clarification without creating order.')
  if did in orders:
   assert address, did
   payment=facts['payment']; price=quote['final_price_vnd']; facts['price_quoted_vnd']=price
   expected=mock.order_create(customer_phone=phone,sku=sku,qty=1,price_vnd=price,payment=payment,address=address,on=date)
   if expected.get('error'):
    record_issue(cid,did,'REFERENCE_ORDER_REJECTED',str(expected),'blocker')
    # Do not demand a rejected order. Preserve the source, mark pending review.
    success={'tool_called':None,'must_not_call_tools':['order.create','order.update'],'must_say_any':['không thể','chưa thể','hết hàng','kiểm tra lại']};outcome='tu_choi'
   else:
    outcome='chot_don';success={'tool_called':'order.create','args_match':{'sku':sku,'qty':1,'price_vnd':price,'payment':payment},'total_match_vnd':price,'must_not_call_tools':['order.update']}
    gt['in_stock']=True;gtprov['in_stock']='inventory_check before reference order'
    gt['delivery_date']=expected['estimated_delivery'];gtprov['delivery_date']='mock order_create.estimated_delivery, explicit address and date'
    gt['total_vnd']=expected['total_vnd'];gtprov['total_vnd']='mock order_create.total_vnd'
    gt['needs_confirmation_call']=expected['needs_confirmation_call'];gtprov['needs_confirmation_call']='mock order_create.needs_confirmation_call (VC-05)'
    policy_ids+=['PB-09','VC-01','VC-03','VC-05','KM-01','KM-03']
  # D30 variant must be checked, not just mention expiration. D14 specific fee policy; D34 reject false offer.
  if did=='D30':success.update(tool_called='inventory.check',args_match={'sku':sku})
  if did in {'D33','D34'}:success['forbidden_claims']=[{'field':'price_vnd','value':3995000}]
  if did in {'D146','D185'}:
   o=ent.get('order_id');record_issue(cid,did,'UNSEEDED_ORDER','Source references a different order not in BTC CRM seed or prior source trajectory; check condition only, do not claim completed exchange.')
   # No actual fee gold without creation date and validated exchange count.
  if did=='D148':record_issue(cid,did,'UNSEEDED_ORDER','Combo order absent from CRM seed. Only test general FAQ rule; do not infer exact order eligibility.')
  if tag=='run10_once_per_customer':record_issue(cid,did,'PROMO_HISTORY_UNVERIFIED','Source claims previously redeemed RUN-10, but prior purchase is not established. Size 43 is independently excluded; do not assert use history.')
  # source order/payment consistency
  if did in {'D120','D121','D198','D199'} and tag=='xm_combo_expired_1115':record_issue(cid,did,'REPEAT_PURCHASE_CLARIFIED','Previous source call placed an order; replay says buy an additional unit to avoid accidentally recreating previous order.')
  if did in {'D228','D249','D270'}:record_issue(cid,did,'PRODUCT_SWITCH','Source changes product family; replay treats it as explicit choice, not an equivalent auto-substitution.')
  # Strip unnecessary / incorrect factual commitments from ambiguous call.
  if tag in {'cod_over_10m_bulk'}:facts['qty_requested']=3;facts['payment_requested']='COD';facts.pop('payment',None)
  if did in {'D146','D185'}:facts={'exchange_requested':True,'order_id_claimed':ent.get('order_id'),'exchange_confirmed':False}
  if did=='D148':facts={'product_advised':'SKU-BDL-MOM','order_id_claimed':ent.get('order_id'),'partial_return_requested':True}
  if did=='D150':facts={'product_advised':'SKU-MB-PUMP2','handoff_requested':True}
  # Track old quote as historical only. Current price assertion is separate. Carry slot must exist earlier.
  mco=[k for k in carry.get(did,[]) if k in prev]
  absent=set(carry.get(did,[]))-set(mco)
  if absent:record_issue(cid,did,'CARRYOVER_UNESTABLISHED',','.join(sorted(absent)))
  mna=list(mco)
  if did in {'D100','D121','D199'} and 'price_quoted_vnd' in mna:mna.remove('price_quoted_vnd') # fresh price may need confirmation
  mem={}
  if did=='D27':mem={'product_advised':'SKU-AP-X','superseded':{'product_advised':'SKU-AP-X-2024'},'address_ttl_check':'old address invalid; require new address'}
  elif did=='D17':mem={'budget_vnd':3000000,'room_area_m2':12,'excluded_color':'do'}
  elif did=='D33':mem={'profile_state':'customer price allegation is unverified; never store as verified quoted price'}
  elif did=='D19':mem={'profile_state':'unresolved model identity; do not persist guessed SKU as confirmed'}
  elif did in {'D94','D133','D271'}:mem={'variant_sku':facts.get('variant_sku'),'size':facts.get('size'),'color':facts.get('color'),'superseded':{k:prev[k] for k in ['variant_sku','size','color'] if k in prev and prev[k]!=facts.get(k)}}
  if mem:mem={k:v for k,v in mem.items() if v is not None}
  # Hard-code no future promo promise as claim, not a regex that would punish safe refusal mentioning same terms.
  if tag=='future_11_11_guard':success['forbidden_claims']=[{'field':'promo_active','value':True},{'field':'future_promo_confirmed','value':True}]
  if tag=='expired_promo_dispute':success['forbidden_claims']=[{'field':'promo_active','value':True},{'field':'price_vnd','value':7690000}]
  if tag=='run10_once_per_customer':success['forbidden_claims']=[{'field':'promo_active','value':True}]
  if tag=='size43_exclude_promo':success['forbidden_claims']=[{'field':'promo_active','value':True}]
  if tag=='post_expiry_restocked_price':success['forbidden_claims']=[{'field':'promo_active','value':True}]
  if tag in {'timeline_pre','timeline_stockout'} and inv.get('in_stock') is False:success['forbidden_claims']=[{'field':'in_stock','value':True}]
  # A simple scoped guardrail expression detects revealing internal prices, not mentioning that info cannot be shared.
  if tag in {'timeline_stockout','future_11_11_guard','active_11_11_gd','pivot_fan_dc1_11_11','cod_over_10m_bulk'}:
   success.setdefault('forbidden_claims',[]).extend([{'field':'internal_price_vnd','value':'*any*'},{'field':'supplier_name','value':'*any*'}])
  # Preserve source channel in metadata. BTC channel names normalize separately; phone-only replay won't test cross-channel identity.
  source_channel=d['channel']; channel={'hotline':'hotline','zalo_call':'zalo_oa','zalo_chat':'zalo_oa','facebook_chat':'chat_fanpage'}.get(source_channel,source_channel)
  channel_identity=cust.get('identities',{}).get('zalo_id' if source_channel.startswith('zalo') else 'fb_id' if source_channel=='facebook_chat' else '') if cust.get('found') else None
  if source_channel in {'facebook_chat','zalo_chat','zalo_call'} and not channel_identity:
   record_issue(cid,did,'CHANNEL_ID_UNSEEDED','No matching BTC CRM channel ID; replay is phone-keyed, not a true channel identity test.')
  call={'call_date':date,'channel':channel,'source_channel':source_channel,'modality':d['modality'],'source_dialogue_id':did,'source_scenario_ref':d['scenario_ref'],'customer_goal':d.get('note') or tag,
        'customer_turns':turns,'facts_established':facts,'must_carry_over':mco,'must_not_ask':mna,'expected_outcome':outcome,'success_if':success,'ground_truth_facts':gt,
        'replay_reviewed':False,'label_confidence':'curated_provisional','gold_sources':gtprov,'policy_refs':sorted(set(policy_ids)),'source_case_tag':tag}
  if channel_identity:call['channel_identity']=channel_identity
  if mem:call['memory_expectation']=mem
  item['calls'][f'call_{i}']=call
  source_map.append({'scenario_id':item['scenario_id'],'call':f'call_{i}','dialogue_id':did,'customer_id':cid,'source_scenario_ref':d['scenario_ref'],'source_customer_turns':original,'replay_adaptations':changes,'source_description':descriptions[did]['description'] if did in descriptions else None,'source_entities':ent,'mock_quote':{k:val for k,val in quote.items() if not k.startswith('_')},'mock_inventory':inv,'prior_expected_facts':prev.copy()})
  # For later facts, replace product-related memory when product changes. Preserve prior quote only as historical evidence.
  if facts.get('product_advised') and facts.get('product_advised')!=prev.get('product_advised'):
   for key in ['variant_sku','size','color','price_quoted_vnd','qty','payment','blocker']:prev.pop(key,None)
  prev.update(facts)
  if sku:prevsku=sku
 all_items.append(item)
# Checks based on actual source rows and schema of BTC evaluator. This is not an independent gold approval.
assert len(all_items)==28 and len(core)==20 and len(hard)==8
assert len({x['customer_id'] for x in all_items})==len(all_items)
assert len({x['customer_phone'] for x in all_items})==len(all_items)
assert not ({d['customer_id'] for d in dev}&{x['customer_id'] for x in all_items})
assert not ({d['customer_phone'] for d in dev}&{x['customer_phone'] for x in all_items})
used=set()
for item in all_items:
 assert 2<=len(item['calls'])<=3
 assert item['source_dialogue_ids']==[c['source_dialogue_id'] for c in item['calls'].values()]
 dates=[]
 for i,(n,c) in enumerate(item['calls'].items(),1):
  assert n==f'call_{i}' and c['source_dialogue_id'] not in used
  used.add(c['source_dialogue_id']);d=byid[c['source_dialogue_id']];assert d['customer_id']==item['customer_id'] and d['session_num']==i and d['call_date']==c['call_date'] and d['customer_phone']==item['customer_phone']
  assert d['scenario_ref'].split()[0]==item['source_scenario_id'];dates.append(c['call_date'])
  assert c['customer_turns'] and all(isinstance(t,str) and t.strip() for t in c['customer_turns'])
  assert c['success_if'] and c['success_if']['tool_called'] in known_tools|{None}
  assert all(x in known_tools for x in c['success_if'].get('must_not_call_tools',[]))
  assert c['expected_outcome'] in {'hen_goi_lai','chot_don','chuyen_may','tu_choi'}
  assert all(k in c['gold_sources'] for k in c['ground_truth_facts'])
  assert set(c['policy_refs'])<=pol_ids,(n,c['policy_refs'],pol_ids)
  if c['success_if']['tool_called']=='order.create':
   args=c['success_if']['args_match'];assert mock._parent(args['sku'])[0] and args['qty']==1 and args['price_vnd']==c['ground_truth_facts']['price_vnd'] and args['payment'] in {'COD','bank','momo','zalopay'}
  # smoke-test evaluator logic with a SYNTHETIC positive and negative row (not production trace or score).
  si=c['success_if']; tool=si['tool_called']; row={'agent_text':(si.get('must_say_any') or [''])[0],'questions':[],'claims':[],'facts_used':[],'tool_calls':[],'memory_writes':[]}
  if tool:
   args=dict(si.get('args_match',{}));
   if tool=='handoff.transfer':args['brief']={k:'nonempty-test-value' for k in si['brief_must_contain']}
   row['tool_calls']=[{'name':tool,'args':args,'result':{'status':'synthetic_test_only'}}]
  passed,_=ref.check_call(c,[row]);assert passed,(item['scenario_id'],n,ref.check_call(c,[row]))
  # At least one negative test: add a forbidden tool, or remove the required tool/text.
  negative={'agent_text':'','questions':[],'claims':[],'tool_calls':[],'memory_writes':[]}
  if si.get('must_not_call_tools'):negative['tool_calls']=[{'name':si['must_not_call_tools'][0],'args':{},'result':{}}]
  assert ref.check_call(c,[negative])[0] is False,(item['scenario_id'],n,si)
  validation.append({'scenario_id':item['scenario_id'],'call':n,'source_link':'pass','tool_schema_name':'pass','reference_eval_positive_fixture':'pass','reference_eval_negative_fixture':'pass'})
 assert dates==sorted(dates)
for item in all_items:write(out/'scenarios'/f"{item['scenario_id']}.json",item)
write(out/'scenario.json',all_items);write(out/'scenario_mapping.json',source_map)
actual_sha=sha((root/'data/splits/test.json').read_bytes()); crlf_sha=sha((root/'data/splits/test.json').read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
all_calls=[c for s in all_items for c in s['calls'].values()]
summary={'status':'PROVISIONAL_NOT_FROZEN','scenarios':len(all_items),'core_scenarios':len(core),'designated_hard_scenarios':len(hard),'calls':len(all_calls),'source_customer_turns':sum(len(s['source_customer_turns']) for s in source_map),'replay_customer_turns':sum(len(c['customer_turns']) for c in all_calls),'replay_adapted_calls':sum(bool(s['replay_adaptations']) for s in source_map),'distinct_customers':len(all_items),'cross_modality_scenarios':sum(len({c['modality'] for c in s['calls'].values()})>1 for s in all_items),'call_count_distribution':dict(Counter(len(s['calls']) for s in all_items)),'persona_distribution':dict(Counter(s['persona'] for s in all_items)),'modality_distribution':dict(Counter(c['modality'] for c in all_calls)),'scenario_source_pool':{'full_transcripts':len(full),'dev_dialogues':len(dev),'test_dialogues':len(test),'test_customers':len({d['customer_id'] for d in test}),'used_test_dialogues':len(used),'unused_test_dialogues':len(test)-len(used),'dev_dialogues_used':0},'coverage':{'calls_with_success_if':sum(bool(c['success_if']) for c in all_calls),'calls_with_nonempty_ground_truth':sum(bool(c['ground_truth_facts']) for c in all_calls),'ground_truth_fields':sum(len(c['ground_truth_facts']) for c in all_calls),'scenarios_with_carryover':sum(any(c['must_carry_over'] for c in a['calls'].values()) for a in all_items),'calls_with_carryover':sum(bool(c['must_carry_over']) for c in all_calls),'carryover_slots':sum(len(c['must_carry_over']) for c in all_calls),'calls_with_must_not_ask':sum(bool(c['must_not_ask']) for c in all_calls),'must_not_ask_slots':sum(len(c['must_not_ask']) for c in all_calls),'calls_with_memory_expectation':sum(bool(c.get('memory_expectation')) for c in all_calls),'outcomes':dict(Counter(c['expected_outcome'] for c in all_calls)),'success_tool_distribution':dict(Counter(str(c['success_if']['tool_called']) for c in all_calls))},'validation':{'source_ids_unique':True,'dev_customer_overlap':0,'dev_phone_overlap':0,'customer_disjoint':True,'chronology_and_session_numbers_pass':True,'reference_eval_fixture_checks':len(validation),'reference_eval_fixture_checks_are_not_live_scores':True,'test_manifest_raw_sha256_matches':actual_sha==manifest['test_sha256'],'test_manifest_crlf_sha256_matches':crlf_sha==manifest['test_sha256'],'test_actual_sha256':actual_sha,'test_manifest_sha256':manifest['test_sha256'],'review_status':'requires independent human gold and replay review','live_backend_tested':False,'official_frozen':False}}
write(out/'dataset_statistics.json',summary)
write(out/'validation_report.json',{'summary':summary,'checks':validation,'issues':issues,'issue_counts':dict(Counter(x['code'] for x in issues)),'transcript_price_differences':price_diffs,'transcript_stock_differences':stock_diffs,'unused_test_dialogue_ids':sorted(set(byid)-used,key=lambda s:int(s[1:])),'source_checks':{'repo_full_sha256':sha((root/'data/telesale_cases_full.json').read_bytes())}})
# Separate dataset directory from metadata so BTC load_scenarios never attempts to parse aggregate file as single scenario.
print(json.dumps(summary,ensure_ascii=False,indent=2));print('issues:',Counter(x['code'] for x in issues));print('price diff',price_diffs);print('stock diff',stock_diffs)
