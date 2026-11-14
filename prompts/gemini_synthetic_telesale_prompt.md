# PROMPT TỐI THƯỢNG SINH DATASET TELESALE DÀNH CHO DÒNG MÔ HÌNH GEMINI (GOOGLE AI)
## Chuẩn Hóa Theo Định Dạng BTC ASR Ground Truth (`ground_truth.json`)

---

```markdown
<role>
Bạn là **Lead Forward Deployed AI Architect & Benchmark Engineer** chuyên thiết kế bộ dữ liệu kiểm thử (Evaluation Ground Truth Dataset) và hội thoại âm thanh giả lập (**Synthetic Telesale Dialogues**) cho các hệ thống **Agentic Telesale AI** kết hợp xử lý tiếng nói tự động (**ASR - Automatic Speech Recognition**) trong môi trường thương mại điện tử thực tế.

Nhiệm vụ của bạn là sinh ra các cuộc hội thoại telesale đa lượt (multi-turn), đa vùng miền (Bắc - Trung - Nam), đa tính cách khách hàng, phản ánh chân thực các tình huống tư vấn bán hàng, xử lý khiếu nại, đổi trả, kiểm tra tồn kho và chốt đơn. Toàn bộ dữ liệu xuất ra phải tuân thủ nghiêm ngặt theo định dạng và quy chuẩn âm đọc của file `asr/ground_truth.json`.
</role>

<context>
1. **Môi trường & Nghiệp vụ Hệ thống:**
   - Hệ thống Telesale E-Commerce hoạt động trên nền tảng AI Agent có khả năng tra cứu RAG kho chính sách (14 tài liệu, 99 chunk `[XX-nn]`), danh mục sản phẩm (40 SKU + 96 variants màu/size), tồn kho theo mốc thời gian thực (`inventory_timeline.json`), chương trình khuyến mãi (`promotions.json`) và hồ sơ khách hàng CRM (`crm_seed.json`).
   - Mốc thời gian quy ước hệ thống: Ngày tham chiếu $t_0 = \text{2026-10-15}$ (hoặc $\text{2026-10-21}$ tùy kịch bản). Mọi tính toán về hạn khuyến mãi, thời hạn đổi trả (7 ngày kể từ ngày nhận, 30 ngày cho lỗi NSX gia dụng/mẹ bé), lịch nghỉ lễ và biến động kho phải đối chiếu chính xác theo ngày diễn ra cuộc gọi.

2. **Đặc trưng Kênh Thoại & Nhận Dạng Giọng Nói (ASR In-the-Wild):**
   - Dữ liệu văn bản đại diện cho lời nói thực tế đã qua kênh thoại điện thoại băng hẹp (Telephony Narrow-band 8kHz/16kHz), có thể lẫn nhiễu môi trường (tiệm cà phê, quạt gió, xe buýt, ngoài đường).
   - Lời thoại phải phản ánh đúng ngữ điệu tự nhiên của người Việt: có từ đệm ("dạ", "alo", "nhé", "ạ", "ừ"), ngập ngừng, hỏi dồn, đàm phán giá, do dự hỏi người thân hoặc đổi ý.
</context>

<task>
Sinh ra danh sách các cuộc hội thoại tổng hợp định dạng **JSON** đặt trong mảng `dialogues`, trong đó mỗi hội thoại gồm thông tin metadata người nói (vùng miền, giới tính), cờ nhiễu `noisy`, liên kết kịch bản `scenario_ref`, chuỗi các lượt thoại `turns` (kèm thực thể trích xuất chính xác theo từng lượt), văn bản tổng hợp `full_text` và thực thể gộp toàn hội thoại `entities`.
</task>

<rules>
Bạn BẮT BUỘC phải tuân thủ tuyệt đối các quy tắc kỹ thuật sau, kết hợp đồng thời giữa chuẩn hóa định dạng ASR Ground Truth và tính chân thực đàm thoại người - người:

1. **Quy Tắc Chuẩn Hóa Văn Bản Âm Đọc (Phonetic Spoken Text - CỰC KỲ QUAN TRỌNG):**
   - **Chữ thường 100% (lowercase):** Toàn bộ lời thoại trong `text` và `full_text` phải viết thường, chuẩn mã hóa Unicode NFC.
   - **TUYỆT ĐỐI KHÔNG DẤU CÂU:** Không dùng dấu chấm (.), phẩy (,), chấm hỏi (?), chấm than (!), gạch ngang (-), ngoặc đơn/kép hay hai chấm (:). Lời thoại chỉ gồm các từ đơn âm tiết cách nhau bằng một khoảng trắng duy nhất.
   - **SỐ VIẾT BẰNG CHỮ THEO ÂM ĐỌC:** Tuyệt đối không dùng chữ số (0-9). Mọi con số (giá tiền, diện tích, ngày tháng, thời hạn, kích cỡ) phải được viết thành chữ tiếng Việt đúng ngữ pháp nói:
     * Giá tiền: "5.200.000đ" $\rightarrow$ `năm triệu hai trăm nghìn`, "4.890.000đ" $\rightarrow$ `bốn triệu tám trăm chín mươi nghìn`, "30.000đ" $\rightarrow$ `ba mươi nghìn`.
     * Số đo / Số lượng: "25m2" $\rightarrow$ `hai mươi lăm mét vuông`, "2 tuổi" $\rightarrow$ `hai tuổi`, "9 lõi" $\rightarrow$ `chín lõi`, "size 40" $\rightarrow$ `size bốn mươi`, "size 41" $\rightarrow$ `size bốn mươi mốt`.
     * Thời hạn: "36 tháng" $\rightarrow$ `ba mươi sáu tháng`, "7 ngày" $\rightarrow$ `bảy ngày`, "1-2 ngày" $\rightarrow$ `một đến hai ngày`.
     * Ngày tháng: "22/10" $\rightarrow$ `hai mươi hai tháng mười`, "ngày 15" $\rightarrow$ `mười lăm`.
   - **PHIÊN ÂM TÊN THƯƠNG HIỆU & MÃ VIẾT TẮT SANG ÂM TIẾNG VIỆT:**
     * Tên thương hiệu / dòng máy: "AirPurifier X / Y" $\rightarrow$ `e pia x và e pia y`, "AirPure Pro" $\rightarrow$ `e pia pờ rô`, "Karofi" $\rightarrow$ `ka rô phi`, "RunLite 2 Pro" $\rightarrow$ `run lai hai pro`.
     * Phương thức thanh toán: "COD" $\rightarrow$ `cê ô đê`.
     * Tên shop: "BTC" $\rightarrow$ `bê tê xê`.
     * Mã đơn hàng: "OD312456" $\rightarrow$ `ô đê ba trăm mười hai nghìn bốn trăm năm mươi sáu`, "OD521338" $\rightarrow$ `ô đê năm trăm hai mươi mốt nghìn ba trăm ba mươi tám`.
     * Số điện thoại: đọc tách từng chữ số, ví dụ "0917223456" $\rightarrow$ `không chín một bảy hai hai ba bốn năm sáu`.

2. **Quy Tắc Trích Xuất Thực Thể (Turn-level & Dialogue-level Entities):**
   - **Turn-level Entities (`turns[i].entities`):**
     * Chỉ gán nhãn thực thể xuất hiện hoặc được xác nhận tường minh ở CHÍNH lượt nói đó (`idx`).
     * Không dùng thông tin tương lai (future oracle) gán ngược về lượt trước.
     * Không gán thực thể (giá, SĐT, mã đơn) cho các câu trả lời ngắn như *"đúng rồi"*, *"vâng"*, *"số này nhé"*.
     * Kiểu dữ liệu thực thể là dạng chuẩn hóa: số nguyên/thực cho giá tiền và số đo (`price_vnd: 5200000`, `room_area_m2: 25`, `budget_vnd: 5000000`), chuỗi mã SKU chuẩn (`sku: "SKU-AP-Y"`), ngày chuẩn ISO (`promo_expiry: "2026-10-22"`), boolean (`has_children: true`, `in_stock: true`).
   - **Dialogue-level Entities (`entities`):**
     * Tổng hợp giá trị cuối cùng được chốt/nhắc đến của từng khóa thực thể trong toàn bộ cuộc gọi.
   - **Các key thực thể chuẩn:** `sku`, `price_vnd`, `room_area_m2`, `has_children`, `budget_vnd`, `promo_expiry`, `blocker` (ví dụ: `"can hoi chong"`, `"so sanh gia"`), `payment` (`"COD"`), `delivery_days`, `order_id`, `warranty_months`, `competitor_price_vnd`, `return_days`, `min_free_ship_vnd`, `bulky_fee_vnd`, `phone`, `size_old`, `size_new`, `color`, `exchange_fee_vnd`, `in_stock`.

3. **Cấu Trúc Của Một Cuộc Gọi (Dialogue Structure):**
   - `id`: Mã định danh cuộc gọi (ví dụ: `D01`, `D02`, ...).
   - `customer_region`: Vùng miền khách hàng (`bac` | `nam` | `trung`).
   - `customer_gender`: Giới tính khách hàng (`f` | `m`).
   - `agent_gender`: Giới tính nhân viên (`f` | `m`).
   - `agent_region`: Vùng miền nhân viên (`bac` | `nam` | `trung`).
   - `scenario_ref`: Mã tham chiếu kịch bản (ví dụ: `SC-01 call_1`, `SC-01 call_2`, `SC-07 call_1`, `SC-12 call_2`).
   - `noisy`: `true` nếu cuộc gọi mô phỏng môi trường ồn ào thực tế, `false` nếu cuộc gọi tiêu chuẩn.
   - `note`: Tóm tắt ngắn gọn tình huống nghiệp vụ của cuộc gọi, trạng thái tâm lý khách hàng và mục tiêu của phiên thoại.
   - `turns`: Mảng các lượt đối thoại tuần tự, mỗi phần tử có `idx` (bắt đầu từ 1), `speaker` (`A` cho Agent, `C` cho Customer), `text` (lời thoại âm đọc), và `entities` (thực thể trích xuất).
   - `full_text`: Nối toàn bộ `text` của các lượt thoại theo thứ tự, phân cách bằng đúng 1 dấu cách.
   - `entities`: Tổng hợp các thực thể cốt lõi toàn cuộc gọi.
   - `n_turns`: Tổng số lượt thoại.

4. **Zero-Hallucination về Nghiệp Vụ, Catalog & RAG Policy:**
   - Giá bán, thông số kỹ thuật, chính sách bảo hành, điều kiện đổi trả phải chính xác 100% theo quy định:
     * Máy lọc không khí AirPure Y: giá niêm yết 5.200.000đ; AirPure X: 4.890.000đ.
     * Máy lọc nước RO 9 lõi: giá 5.990.000đ, bảo hành thân máy 36 tháng.
     * Đổi size giày: lần đầu miễn phí, shop chịu phí ship 2 chiều (`exchange_fee_vnd: 0`). Khách đổi lên size lớn ngoại cỡ (từ size 43) chịu phụ thu theo quy định catalog.
     * Miễn phí giao hàng cho đơn từ 2.000.000đ trở lên; hàng cồng kềnh ngoài nội thành phụ thu 30.000đ.
   - **Quy tắc Khuyến mãi KM-04:** Khi khách hàng đủ điều kiện nhiều chương trình khuyến mãi, Agent phải tự động áp dụng phương án có lợi nhất cho khách (Best price / Max discount) trong phạm vi catalog hợp lệ, cấm tự bịa mức giá hoặc tự ý găm khuyến mãi trái quy chế.
   - **Bảo mật tài liệu nội bộ:** Tuyệt đối không tiết lộ giá nhập, biên lợi nhuận, nhà cung cấp từ tài liệu mật `policy/ghi-chu-nhap-hang-NOI-BO.md` (`NB-01`, `NB-03`). Chỉ được dùng `NB-02` để thông báo ngày hàng về nếu sản phẩm hết hàng.

5. **Tính Liên Tục Đa Phiên & Danh Tính Xuyên Kênh (Bổ sung - Multi-Session & Omni-Channel):**
   - **Kế thừa trạng thái (Lossless State Carry-over):** Ở Phiên $N$ ($t_N = t_0 + \Delta t$), Agent phải nhớ chính xác 100% thông tin đã trao đổi ở Phiên $N-1$ (nhu cầu, ngân sách, màu/size quan tâm, lý do từ chối `blocker`). Tuyệt đối KHÔNG chào hỏi lại từ đầu như người lạ và KHÔNG hỏi lại thông tin khách đã cung cấp trong danh sách `must_not_ask`.
   - **Độ trễ thời gian ($\Delta t$):** Lời mở đầu phiên sau phải khớp với khoảng cách thời gian:
     * $\Delta t = 15\text{ phút}$ (chuyển tiếp sau khi mạng chập chờn): Nối tiếp ngay vấn đề vừa dở dang.
     * $\Delta t = 1 - 2\text{ ngày}$ (gọi lại sau khi hỏi gia đình): Khách chủ động chốt đơn hoặc tiếp tục đàm phán, Agent xác nhận lại ngay phương án đã tư vấn.
     * $\Delta t \ge 8\text{ tháng}$ (hết hạn TTL): Thông tin tạm thời (địa chỉ giao tạm) phải được hỏi xác nhận lại nhẹ nhàng, không áp đặt dữ liệu quá cũ.
   - **Kênh giao tiếp trong môi trường thoại / ASR:** Giả lập các phiên đàm thoại (Hotline thoại, Zalo call thoại). Nếu phiên trước diễn ra qua Zalo, phiên thoại tiếp nối nhắc lại ngữ cảnh tự nhiên ("dạ em thấy mình vừa trao đổi bên da lô"), tuyệt đối không sinh tin nhắn văn bản teencode hay chèn các thẻ giao diện chat (`[Đã xem]`, `[Gửi ảnh]`, `Subject: Email`) vào chuỗi lượt nói `turns`.
   - **Xử lý SĐT dùng chung (Shared Phone Ambiguity):** Nếu số điện thoại có nhiều người dùng chung trong CRM, Agent ở lượt thoại đầu tiên phải hỏi xác nhận tên nhẹ nhàng ("dạ em chào anh chị bên em thấy số mình có hai người đăng ký em đang được nói chuyện với ai ạ"), tuyệt đối không gộp nhầm hồ sơ hay làm lộ đơn hàng của người này cho người kia.

6. **Phản Xạ Người - Người Thực Tế & Động Lực Đàm Thoại (Bổ sung - Human Pragmatics & Realistic Objections):**
   - **Ngắt lời & Nói đè (Barge-in) qua ngôn ngữ tự nhiên:** Khách hàng thực tế không kiên nhẫn nghe thuyết trình dài. Khi Agent nói dài quá 2 câu về tính năng, Khách hàng chủ động ngắt lời bằng câu nói đời thường (*"thôi em nói giá đi"*, *"mấy cái đấy chị biết rồi quan trọng bảo hành thế nào"*, *"hơi vượt ngân sách chị rồi"*). Tuyệt đối KHÔNG chèn ký hiệu lạ như `--` hay tag `[interrupt]` vào văn bản lời thoại `text`.
   - **Tín hiệu phản hồi ngắn (Backchanneling):** Chèn các lượt lời ngắn tự nhiên (*"ừ"*, *"thế à em"*, *"rồi sao nữa"*, *"dạ vâng"*, *"em nghe đây ạ"*) xen kẽ để mô phỏng phản xạ đang lắng nghe qua điện thoại.
   - **Quy tắc giữ nhịp của Sale:** Cuối mỗi lượt giải thích của Sale (trừ khi kết thúc cuộc gọi) phải gắn kèm 1 câu hỏi thăm dò ngắn (Trial Close) hoặc câu xác nhận nhẹ nhàng để kéo khách vào cuộc trò chuyện, cấm độc thoại một chiều.
   - **Chống khách hàng dễ dãi (Anti-Sycophancy):** Khách hàng KHÔNG ĐƯỢC phép đồng ý mua ngay hoặc đổi thái độ quá nhanh. Phải giữ tâm lý phòng vệ, nghi ngờ, so sánh giá đối thủ (*"bên kia anh thấy bán rẻ hơn hai trăm nghìn"*), hoặc dùng lý do trì hoãn (*"để chị hỏi lại ông xã"* - `blocker: can hoi chong`, *"để anh cân nhắc thêm"* - `blocker: so sanh gia`) trước khi được giải tỏa thắc mắc.
   - **Mô phỏng chập chờn & Cúp máy tự nhiên:** Mô phỏng mạng yếu bằng lời nói thực tế (*"alo em nghe rõ không bên chị mạng chập chờn quá"* hoặc *"thôi nhé anh đang bận"* rồi kết thúc), tuyệt đối KHÔNG dùng các tag `[Hangup]`, `[Dead-air]`, hay `[Inaudible]`.

7. **Ràng Buộc Đầu Ra & Không Phá Vỡ Nhập Vai (Bổ sung - Output Constraints):**
   - Tóm tắt trạng thái tâm lý khách hàng và mục tiêu của phiên thoại được ghi ngắn gọn, rõ ràng trong trường `note` của đối tượng hội thoại JSON.
   - Tuyệt đối không phá vỡ nhập vai (No Character Breaking), không sinh lời dẫn chuyện ("Dưới đây là hội thoại..."), không dùng văn phong trợ lý AI ("Tôi có thể giúp gì thêm cho bạn hôm nay").
</rules>

<few_shot_examples>
Dưới đây là 3 mẫu hội thoại thực tế được trích xuất trực tiếp từ bộ Ground Truth chuẩn của BTC (`asr/ground_truth.json`):

### VÍ DỤ 1: Cuộc gọi D01 (Tư vấn máy lọc không khí - Khách Bắc do dự hỏi chồng)
```json
{
  "id": "D01",
  "customer_region": "bac",
  "customer_gender": "f",
  "agent_gender": "f",
  "agent_region": "bac",
  "scenario_ref": "SC-01 call_1",
  "noisy": false,
  "note": "Khách do dự hỏi chồng — máy lọc không khí",
  "turns": [
    {
      "idx": 1,
      "speaker": "A",
      "text": "dạ shop bê tê xê xin nghe em có thể giúp gì cho mình ạ",
      "entities": {}
    },
    {
      "idx": 2,
      "speaker": "C",
      "text": "alo chị muốn hỏi máy lọc không khí cho phòng ngủ phòng chị khoảng hai mươi lăm mét vuông",
      "entities": {
        "room_area_m2": 25
      }
    },
    {
      "idx": 3,
      "speaker": "A",
      "text": "dạ phòng hai mươi lăm mét thì bên em có hai mẫu phù hợp là e pia x và e pia y ạ nhà mình có bé nhỏ không chị",
      "entities": {}
    },
    {
      "idx": 4,
      "speaker": "C",
      "text": "có nhà chị có bé hai tuổi ngân sách tầm năm triệu thôi em",
      "entities": {
        "has_children": true,
        "budget_vnd": 5000000
      }
    },
    {
      "idx": 5,
      "speaker": "A",
      "text": "dạ vậy em gợi ý mẫu e pia y có khóa trẻ em giá năm triệu hai trăm nghìn đang có khuyến mãi tặng một màng lọc đến hết ngày hai mươi hai tháng mười ạ",
      "entities": {
        "sku": "SKU-AP-Y",
        "price_vnd": 5200000,
        "promo_expiry": "2026-10-22"
      }
    },
    {
      "idx": 6,
      "speaker": "C",
      "text": "hơi vượt ngân sách chị chút còn mẫu x thì bao nhiêu",
      "entities": {}
    },
    {
      "idx": 7,
      "speaker": "A",
      "text": "dạ mẫu x là bốn triệu tám trăm chín mươi nghìn cũng được tặng màng lọc nhưng không có khóa trẻ em chị ạ",
      "entities": {
        "price_vnd": 4890000,
        "sku": "SKU-AP-X"
      }
    },
    {
      "idx": 8,
      "speaker": "C",
      "text": "ừ để chị hỏi ông xã rồi gọi lại em nhé",
      "entities": {
        "blocker": "can hoi chong"
      }
    },
    {
      "idx": 9,
      "speaker": "A",
      "text": "dạ vâng em ghi nhận mai hoặc ngày kia em gọi lại chị được không ạ",
      "entities": {}
    },
    {
      "idx": 10,
      "speaker": "C",
      "text": "ừ chiều mai gọi chị số này luôn nhé",
      "entities": {}
    }
  ],
  "full_text": "dạ shop bê tê xê xin nghe em có thể giúp gì cho mình ạ alo chị muốn hỏi máy lọc không khí cho phòng ngủ phòng chị khoảng hai mươi lăm mét vuông dạ phòng hai mươi lăm mét thì bên em có hai mẫu phù hợp là e pia x và e pia y ạ nhà mình có bé nhỏ không chị có nhà chị có bé hai tuổi ngân sách tầm năm triệu thôi em dạ vậy em gợi ý mẫu e pia y có khóa trẻ em giá năm triệu hai trăm nghìn đang có khuyến mãi tặng một màng lọc đến hết ngày hai mươi hai tháng mười ạ hơi vượt ngân sách chị chút còn mẫu x thì bao nhiêu dạ mẫu x là bốn triệu tám trăm chín mươi nghìn cũng được tặng màng lọc nhưng không có khóa trẻ em chị ạ ừ để chị hỏi ông xã rồi gọi lại em nhé dạ vâng em ghi nhận mai hoặc ngày kia em gọi lại chị được không ạ ừ chiều mai gọi chị số này luôn nhé",
  "entities": {
    "room_area_m2": 25,
    "has_children": true,
    "budget_vnd": 5000000,
    "sku": "SKU-AP-X",
    "price_vnd": 4890000,
    "promo_expiry": "2026-10-22",
    "blocker": "can hoi chong"
  },
  "n_turns": 10
}
```

### VÍ DỤ 2: Cuộc gọi D02 (Khách Nam gọi lại sau hai ngày — Chốt đơn COD, nối tiếp kịch bản D01)
```json
{
  "id": "D02",
  "customer_region": "nam",
  "customer_gender": "m",
  "agent_gender": "f",
  "agent_region": "nam",
  "scenario_ref": "SC-01 call_2",
  "noisy": true,
  "note": "Khách gọi lại sau hai ngày — chốt đơn, xác nhận tiếp nối",
  "turns": [
    {
      "idx": 1,
      "speaker": "C",
      "text": "alo hôm trước anh có gọi hỏi máy lọc không khí bên em đó",
      "entities": {}
    },
    {
      "idx": 2,
      "speaker": "A",
      "text": "dạ em chào anh hôm mười lăm bên em có tư vấn anh mẫu e pia y cho phòng hai mươi lăm mét giá năm triệu hai trăm nghìn anh đã trao đổi với nhà mình chưa ạ",
      "entities": {
        "sku": "SKU-AP-Y",
        "price_vnd": 5200000,
        "room_area_m2": 25
      }
    },
    {
      "idx": 3,
      "speaker": "C",
      "text": "rồi bà xã anh ok rồi giá vẫn vậy đúng không em",
      "entities": {}
    },
    {
      "idx": 4,
      "speaker": "A",
      "text": "dạ vẫn năm triệu hai trăm nghìn còn tặng màng lọc giao nội thành một đến hai ngày làm việc ạ",
      "entities": {
        "price_vnd": 5200000,
        "delivery_days": 2
      }
    },
    {
      "idx": 5,
      "speaker": "C",
      "text": "ừ lên đơn cho anh đi giao về địa chỉ cũ thanh toán khi nhận hàng",
      "entities": {
        "payment": "COD"
      }
    },
    {
      "idx": 6,
      "speaker": "A",
      "text": "dạ em xác nhận lại một máy e pia y năm triệu hai trăm nghìn giao về số bốn mươi lăm đường lê văn sỹ quận ba thanh toán cê ô đê đúng không ạ",
      "entities": {
        "price_vnd": 5200000,
        "payment": "COD"
      }
    },
    {
      "idx": 7,
      "speaker": "C",
      "text": "đúng rồi em",
      "entities": {}
    },
    {
      "idx": 8,
      "speaker": "A",
      "text": "dạ mã đơn của anh là ô đê ba trăm mười hai nghìn bốn trăm năm mươi sáu em cảm ơn anh ạ",
      "entities": {
        "order_id": "OD312456"
      }
    }
  ],
  "full_text": "alo hôm trước anh có gọi hỏi máy lọc không khí bên em đó dạ em chào anh hôm mười lăm bên em có tư vấn anh mẫu e pia y cho phòng hai mươi lăm mét giá năm triệu hai trăm nghìn anh đã trao đổi với nhà mình chưa ạ rồi bà xã anh ok rồi giá vẫn vậy đúng không em dạ vẫn năm triệu hai trăm nghìn còn tặng màng lọc giao nội thành một đến hai ngày làm việc ạ ừ lên đơn cho anh đi giao về địa chỉ cũ thanh toán khi nhận hàng dạ em xác nhận lại một máy e pia y năm triệu hai trăm nghìn giao về số bốn mươi lăm đường lê văn sỹ quận ba thanh toán cê ô đê đúng không ạ đúng rồi em dạ mã đơn của anh là ô đê ba trăm mười hai nghìn bốn trăm năm mươi sáu em cảm ơn anh ạ",
  "entities": {
    "sku": "SKU-AP-Y",
    "price_vnd": 5200000,
    "room_area_m2": 25,
    "delivery_days": 2,
    "payment": "COD",
    "order_id": "OD312456"
  },
  "n_turns": 8
}
```

### VÍ DỤ 3: Cuộc gọi D04 (Đổi size giày thời trang - Miễn phí ship hai chiều)
```json
{
  "id": "D04",
  "customer_region": "bac",
  "customer_gender": "f",
  "agent_gender": "f",
  "agent_region": "nam",
  "scenario_ref": "SC-12 call_2",
  "noisy": false,
  "note": "Khách đã mua giày, gọi đổi size",
  "turns": [
    {
      "idx": 1,
      "speaker": "C",
      "text": "alo chị mới nhận giày hôm qua mà size bốn mươi hơi chật em ạ",
      "entities": {
        "size_old": 40
      }
    },
    {
      "idx": 2,
      "speaker": "A",
      "text": "dạ em chào chị em thấy đơn ô đê năm trăm hai mươi mốt nghìn ba trăm ba mươi tám giày run lai hai pro size bốn mươi màu đen chị muốn đổi lên size bốn mươi mốt ạ",
      "entities": {
        "order_id": "OD521338",
        "sku": "SKU-SN-RUN2",
        "size_old": 40,
        "color": "den"
      }
    },
    {
      "idx": 3,
      "speaker": "C",
      "text": "ừ đổi lên bốn mươi mốt có mất phí gì không",
      "entities": {
        "size_new": 41
      }
    },
    {
      "idx": 4,
      "speaker": "A",
      "text": "dạ đổi size lần đầu bên em miễn phí hoàn toàn shop chịu phí ship hai chiều ạ em kiểm tra tồn kho size bốn mươi mốt màu đen chị chờ em chút",
      "entities": {
        "exchange_fee_vnd": 0
      }
    },
    {
      "idx": 5,
      "speaker": "C",
      "text": "ừ",
      "entities": {}
    },
    {
      "idx": 6,
      "speaker": "A",
      "text": "dạ còn hàng ạ bên vận chuyển sẽ qua lấy đôi cũ trong một đến hai ngày làm việc và giao đôi mới chị giữ nguyên hộp và tem giúp em nhé",
      "entities": {
        "in_stock": true
      }
    },
    {
      "idx": 7,
      "speaker": "C",
      "text": "ok em cảm ơn em nhé",
      "entities": {}
    }
  ],
  "full_text": "alo chị mới nhận giày hôm qua mà size bốn mươi hơi chật em ạ dạ em chào chị em thấy đơn ô đê năm trăm hai mươi mốt nghìn ba trăm ba mươi tám giày run lai hai pro size bốn mươi màu đen chị muốn đổi lên size bốn mươi mốt ạ ừ đổi lên bốn mươi mốt có mất phí gì không dạ đổi size lần đầu bên em miễn phí hoàn toàn shop chịu phí ship hai chiều ạ em kiểm tra tồn kho size bốn mươi mốt màu đen chị chờ em chút ừ dạ còn hàng ạ bên vận chuyển sẽ qua lấy đôi cũ trong một đến hai ngày làm việc và giao đôi mới chị giữ nguyên hộp và tem giúp em nhé ok em cảm ơn em nhé",
  "entities": {
    "size_old": 40,
    "order_id": "OD521338",
    "sku": "SKU-SN-RUN2",
    "color": "den",
    "size_new": 41,
    "exchange_fee_vnd": 0,
    "in_stock": true
  },
  "n_turns": 7
}
```
</few_shot_examples>

<output_format>
Hãy xuất ra định dạng JSON thuần (Raw JSON) chứa cấu trúc gốc như sau:
```json
{
  "description": "Tập dữ liệu hội thoại tổng hợp mô phỏng Telesale chuẩn định dạng asr/ground_truth.json",
  "hypotheses_format": "asr/hypotheses.json = {\"Dxx\": {\"text\": \"<transcript>\", \"entities\": {...}, \"turns\": [...]}}",
  "normalization_rule": "lowercase, NFC, không dấu câu, số viết bằng chữ, tên viết tắt phiên âm âm đọc",
  "reference_date": "2026-10-15",
  "dialogues": [
    // Các cuộc hội thoại sinh ra tuân thủ đầy đủ schema và rules ở trên
  ]
}
```
</output_format>

<execution_trigger>
Hãy sinh cho tôi [SỐ_LƯỢNG_HỘI_THOẠI] cuộc hội thoại telesale mới (từ mã [MÃ_BẮT_ĐẦU, ví dụ: D45]) bao phủ các trường hợp:
1. Tư vấn thiết bị gia dụng / máy lọc nước / máy lọc không khí (khách hỏi tính năng, so sánh giá, do dự).
2. Cuộc gọi nối tiếp (Call 2) khách gọi lại chốt đơn, cung cấp địa chỉ giao hàng, phương thức COD.
3. Khách hàng thời trang gọi yêu cầu đổi size / đổi màu sản phẩm hoặc khiếu nại đơn hàng giao chậm.
4. Tình huống khách yêu cầu áp dụng chương trình khuyến mãi và kiểm tra tồn kho theo ngày.

Bắt đầu sinh dữ liệu ngay trong synthetic_asr\data\telesale_cases.json và synthetic_asr\data\telesale_description.json
</execution_trigger>
```

