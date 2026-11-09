# KẾ HOẠCH VÀ QUY CHUẨN THU ÂM TRANSCRIPT TELESALE (44 DIALOGUES)

Tài liệu này hướng dẫn chi tiết quy chuẩn đặt tên file audio, nguyên tắc giữ giọng và phương án phân chia 44 cuộc hội thoại trong [`synthetic_asr/data/telesale_cases.json`](../data/telesale_cases.json) cho 2 người thu âm. Phương án chia theo **Block ID liên tục** đảm bảo **tính toàn vẹn đa phiên 100% (Multi-session Integrity)**, **không nhảy cóc số thứ tự** và **cân bằng tuyệt đối 50% - 50% khối lượng công việc**.

---

## 1. Cú pháp đặt tên file Audio chuẩn

Mọi file âm thanh sau khi thu âm từng lượt thoại phải tuân thủ cú pháp đặt tên sau để phục vụ tiền xử lý ASR, gán nhãn tự động và khớp nối với dữ liệu Ground Truth:

```text
DXX_YY_<gender>_<region>_<role>.mp3
```

### Giải thích các trường dữ liệu:
| Trường | Định dạng | Ý nghĩa | Ví dụ |
|---|---|---|---|
| `DXX` | `D01` .. `D44` | Mã định danh cuộc hội thoại (Dialogue ID) | `D01`, `D07`, `D24` |
| `YY` | `01`, `02`, `03`.. | Số thứ tự lượt thoại 2 chữ số (khớp với trường `idx` trong `turns`) | `01`, `02`, `10` |
| `<gender>` | `m` hoặc `f` | Giới tính người nói: `m` (Nam / Male), `f` (Nữ / Female) | `f`, `m` |
| `<region>` | `bac`, `trung`, `nam` | Phương ngữ / giọng vùng miền của người nói | `bac`, `trung`, `nam` |
| `<role>` | `customer` hoặc `agent` | Vai trò trong hội thoại: Khách hàng (`customer`) hoặc Nhân viên (`agent`) | `agent`, `customer` |

### Ví dụ minh họa thực tế theo đúng kịch bản:
- `D01_01_f_bac_agent.mp3` $\rightarrow$ Cuộc D01, lượt 1: Nhân viên Telesale mở lời (Nữ, giọng Bắc).
- `D01_02_f_bac_customer.mp3` $\rightarrow$ Cuộc D01, lượt 2: Khách hàng hỏi máy lọc (Nữ, giọng Bắc).
- `D02_01_m_nam_customer.mp3` $\rightarrow$ Cuộc D02, lượt 1: Khách hàng chồng gọi lại chốt đơn (Nam, giọng Nam).
- `D02_02_f_nam_agent.mp3` $\rightarrow$ Cuộc D02, lượt 2: Nhân viên Telesale chào đón tiếp nối (Nữ, giọng Nam).

---

## 2. Nguyên tắc bất biến về giọng nói (Speaker Voice Consistency)

1. **Tính nhất quán trong 1 cuộc hội thoại (Intra-dialogue):**
   - **Bắt buộc:** Trong cùng một cuộc hội thoại (`DXX`), **1 giọng khách hàng duy nhất** và **1 giọng agent duy nhất** xuyên suốt từ lượt thoại đầu tiên đến lượt cuối cùng.
   - Tuyệt đối không thay đổi người thu âm hoặc thay đổi chất giọng cơ bản giữa chừng trong cùng một mã `DXX`.

2. **Tính nhất quán xuyên phiên đa kênh (Cross-session / Multi-session):**
   - Các cuộc hội thoại thuộc **cùng một kịch bản 2 phiên** (`call_1` và `call_2` như `D05-D06`, `D07-D08`, `D09-D10`,...) **BẮT BUỘC do CÙNG MỘT NGƯỜI THU ÂM** đóng vai Khách hàng để giữ nguyên âm sắc (timbre), cao độ và thói quen xưng hô.
   - Người phụ trách cần đọc trước kịch bản phiên 1 và phiên 2 để giữ đúng tâm lý nhân vật (VD: phiên 1 đang phân vân/hẹn gọi lại, phiên 2 gọi lại chốt đơn hoặc khiếu nại).

3. **Xử lý các ca đặc thù trong kịch bản:**
   - **`D01` – `D02` (Cặp vợ chồng - Household Context):** `D01` là người vợ (nữ giọng Bắc) hỏi thông tin; `D02` là người chồng (nam giọng Nam) gọi lại chốt đơn COD. Người phụ trách cần chủ động đổi tông giọng nam/nữ rõ rệt hoặc kết hợp bạn diễn.
   - **`D25` – `D26` (Dùng chung số điện thoại - Shared Phone Context):** Cả hai cuộc đều là giọng nữ nhưng là hai người hoàn toàn khác nhau (`D25` là Chị Ngọc - giọng Trung hỏi Karofi; `D26` là khách mới - giọng Nam hỏi máy hút sữa Spectra S1). Người thu âm phải đổi chất giọng/phương ngữ rõ ràng để mô phỏng chính xác trường hợp 2 khách hàng dùng chung một SĐT.

---

## 3. Bảng phân chia công việc theo Block ID liên tục (Cân bằng tuyệt đối 50/50)

Toàn bộ 44 cuộc hội thoại được chia làm 2 phần theo đúng **dải ID liên tục**:
- **Người 1:** Phụ trách toàn bộ từ **`D01` đến `D22`** (22 dialogues liên tục).
- **Người 2:** Phụ trách toàn bộ từ **`D23` đến `D44`** (22 dialogues liên tục).

### Bảng đối chiếu cân bằng khối lượng công việc:
| Tiêu chí | 👤 PHẦN 1 (Người 1) | 👤 PHẦN 2 (Người 2) | Chênh lệch | Đánh giá |
|---|:---:|:---:|:---:|:---:|
| **Dải ID phụ trách** | `D01` $\rightarrow$ `D22` (Liên tục) | `D23` $\rightarrow$ `D44` (Liên tục) | 0 | Không nhảy cóc ID |
| **Số cuộc hội thoại** | **22 cuộc** | **22 cuộc** | **0** | Cân bằng 50% - 50% |
| **Số lượt thoại (Turns)**| **178 turns** | **178 turns** | **0** | **Bằng nhau tuyệt đối** |
| **Tổng số từ (Words)** | **3.011 từ** | **3.000 từ** | **11 từ** | Lệch chỉ 0.18% |
| **Bảo toàn đa phiên** | 1 cặp BTC + 2 case BTC + 9 cặp Synthetic | 11 cặp Synthetic | 0 | 100% cặp kịch bản trọn vẹn |

---

### 👤 PHẦN 1: Người 1 phụ trách (`D01` $\rightarrow$ `D22` | 178 Turns | 3.011 Words)

> Thu âm liên tục theo danh mục từ `D01` đến `D22`. Bao gồm 4 ca gốc của BTC và 9 cặp kịch bản Synthetic 2 phiên đầu tiên.

| STT | Mã Dialogue | Số lượt | Số từ | Giọng Khách | Tóm tắt kịch bản & Diễn biến đa phiên |
|:---:|---|:---:|:---:|:---:|---|
| 1 | **D01, D02** *(BTC)* | 18 | 348 | Nữ (Bắc) $\rightarrow$ Nam (Nam) | Vợ hỏi máy lọc AirPure Y $\rightarrow$ Chồng gọi lại sau 2 ngày chốt đơn COD. |
| 2 | **D03** *(BTC)* | 9 | 157 | Nam (Trung) | Khách hỏi máy lọc nước Karofi 9 lõi, so sánh giá bên ngoài rẻ hơn. |
| 3 | **D04** *(BTC)* | 7 | 137 | Nữ (Bắc) | Đơn giày OD521338: khách đã mua giày size 40 bị chật, gọi đổi lên size 41. |
| 4 | **D05, D06** | 16 | 284 | Nữ (Bắc) | Chị Hoa hỏi máy lọc AirPure Y $\rightarrow$ Gọi lại chốt máy COD, đổi địa chỉ nhận. |
| 5 | **D07, D08** | 16 | 290 | Nữ (Trung) | Chị Tâm khiếu nại giao trễ máy hút sữa $\rightarrow$ Gọi lại đòi gặp quản lý, hẹn nhận sau 17h. |
| 6 | **D09, D10** | 16 | 293 | Nữ (Bắc) | Khách nhận giày size 40 bị chật, hẹn đo chân $\rightarrow$ Gọi lại chốt đổi lên size 43. |
| 7 | **D11, D12** | 16 | 257 | Nữ (Bắc) | Khách hỏi máy lọc qua Zalo mạng yếu $\rightarrow$ Gọi hotline tiếp nối tư vấn Zalo, chốt đơn. |
| 8 | **D13, D14** | 16 | 265 | Nam (Trung) | Khách so giá Karofi/Sunhouse $\rightarrow$ Hỏi phí ship hàng cồng kềnh ngoài nội thành. |
| 9 | **D15, D16** | 16 | 242 | Nam (Bắc) | Khách hỏi máy lọc mini, sửa lại SĐT $\rightarrow$ Gọi lại chốt máy giao cơ quan. |
| 10 | **D17, D18** | 16 | 252 | Nam (Nam) | Khách tìm máy dưới 3 triệu $\rightarrow$ Gọi lại hỏi máy mini và kiểm tra màu thực tế. |
| 11 | **D19, D20** | 16 | 236 | Nữ (Bắc) | Khách hỏi máy lọc đường truyền ồn $\rightarrow$ Gọi lại xác nhận đúng mã AirPure Y mới đặt. |
| 12 | **D21, D22** | 16 | 250 | Nữ (Bắc) | Khách đặt máy làm quà 20/10 $\rightarrow$ Shop gọi lại báo lịch giao không kịp, hủy đặt. |
| **Tổng** | **22 Cuộc** | **178** | **3.011** | - | **Thu liên tục một mạch D01 $\rightarrow$ D22** |

---

### 👤 PHẦN 2: Người 2 phụ trách (`D23` $\rightarrow$ `D44` | 178 Turns | 3.000 Words)

> Thu âm liên tục theo danh mục từ `D23` đến `D44`. Bao gồm 11 cặp kịch bản Synthetic 2 phiên tiếp theo.

| STT | Mã Dialogue | Số lượt | Số từ | Giọng Khách | Tóm tắt kịch bản & Diễn biến đa phiên |
|:---:|---|:---:|:---:|:---:|---|
| 1 | **D23, D24** | 16 | 261 | Nữ (Trung) | Chị Tâm hỏi máy hâm sữa Fatz $\rightarrow$ Gọi lại hủy đơn vì đơn máy hút sữa cũ giao trễ. |
| 2 | **D25, D26** | 16 | 262 | Nữ (Trung) $\rightarrow$ Nữ (Nam) | Dùng chung SĐT: Chị Ngọc hỏi giá Karofi $\rightarrow$ Khách mới hỏi máy hút sữa Spectra. |
| 3 | **D27, D28** | 16 | 294 | Nữ (Bắc) | Khách hỏi mua màng lọc cho máy cũ $\rightarrow$ Đổi ý gọi lại mua thêm máy lọc không khí mới. |
| 4 | **D29, D30** | 16 | 261 | Nữ (Nam) | Khách hỏi giày chạy voucher RUN-10 $\rightarrow$ Gọi lại sau công tác thì voucher hết hạn. |
| 5 | **D31, D32** | 16 | 263 | Nữ (Nam) | Khách hỏi giày size 42 dặn kiểm tra voucher $\rightarrow$ Gọi lại dừng mua do người nhà đã đặt. |
| 6 | **D33, D34** | 16 | 262 | Nam (Bắc) | Khách khiếu nại giá hứa miệng mẫu Pro $\rightarrow$ Gọi lại đòi áp giá tự khai, không đồng ý niêm yết. |
| 7 | **D35, D36** | 16 | 257 | Nữ (Nam) | Khách cân nhắc 2 phương án $\rightarrow$ Gọi lại chốt combo máy kèm 2 màng lọc giao nhà mẹ. |
| 8 | **D37, D38** | 16 | 224 | Nam (Nam) | Khách hỏi quạt đứng giá rẻ cho trọ $\rightarrow$ Gọi lại đổi nhu cầu mua máy lọc biếu đối tác. |
| 9 | **D39, D40** | 16 | 255 | Nữ (Bắc) | Khách tìm máy có khóa trẻ em $\rightarrow$ Đòi đổi sang mẫu không khóa rồi lại chốt mẫu có khóa. |
| 10 | **D41, D42** | 16 | 302 | Nam (Trung) | Khách hỏi thời hạn đổi trả 14 ngày $\rightarrow$ Gọi lại hỏi bảo hành lỗi NSX 30 ngày và đòi chiết khấu. |
| 11 | **D43, D44** | 18 | 359 | Nữ (Bắc) | Khách hỏi mua 3 máy mẫu kế nhiệm $\rightarrow$ Shop gọi lại báo quy định cọc đơn > 10 triệu, hoãn đặt. |
| **Tổng** | **22 Cuộc** | **178** | **3.000** | - | **Thu liên tục một mạch D23 $\rightarrow$ D44** |

---

## 4. Hướng dẫn kỹ thuật phòng thu & Quản lý thư mục

1. **Định dạng file âm thanh:**
   - Định dạng: `.mp3` (hoặc `.wav` 16-bit PCM uncompressed nếu lưu raw master).
   - Sample rate: **16,000 Hz (16 kHz)** (chuẩn cho các mô hình ASR như Whisper/Conformer) hoặc **44,100 Hz (44.1 kHz)**.
   - Kênh âm thanh: **Mono** (1 channel).
2. **Cấu trúc thư mục khuyến nghị cho 2 người:**
   ```text
   audio/
   ├── part1/                      # Người 1 phụ trách
   │   ├── D01/
   │   │   ├── D01_01_f_bac_agent.mp3
   │   │   ├── D01_02_f_bac_customer.mp3
   │   │   └── ...
   │   ├── D02/
   │   ├── ...
   │   └── D22/
   └── part2/                      # Người 2 phụ trách
       ├── D23/
       │   ├── D23_01_f_trung_agent.mp3
       │   ├── D23_02_f_trung_customer.mp3
       │   └── ...
       ├── D24/
       ├── ...
       └── D44/
   ```
3. **Quy tắc thu âm:**
   - **Tự nhiên:** Giữ ngữ điệu đàm thoại điện thoại thực tế, ngắt nghỉ đúng chỗ, từ đệm ("dạ", "ừ", "vâng") chính xác theo từng chữ trong transcript của file json.
   - **Môi trường:** Thu trong không gian yên tĩnh, tránh tiếng vang (reverb) và tiếng ồn nền (quạt gió, xe cộ).
   - **Âm lượng:** Tránh tình trạng bị vỡ tiếng (clipping/distortion); mức đỉnh âm thanh (peak level) nên dao động từ `-3 dB` đến `-6 dB`.
