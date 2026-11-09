# KẾ HOẠCH VÀ QUY CHUẨN THU ÂM TRANSCRIPT TELESALE (44 DIALOGUES)

Tài liệu này hướng dẫn chi tiết quy chuẩn đặt tên file audio, nguyên tắc giữ giọng và phân chia 44 cuộc hội thoại trong [`synthetic_asr/data/telesale_cases.json`](../data/telesale_cases.json) cho 2 người thu âm nhằm đảm bảo **tính toàn vẹn đa phiên (Multi-session Integrity)** và **cân bằng tuyệt đối khối lượng công việc (50% - 50%)**.

---

## 1. Cú pháp đặt tên file Audio chuẩn

Mọi file âm thanh sau khi thu âm phải tuân thủ cú pháp đặt tên sau để phục vụ tiền xử lý ASR, gán nhãn tự động và khớp nối với bộ dữ liệu Ground Truth:

```text
DXX_YY_<gender>_<region>_<role>.mp3
```

### Giải thích các trường:
| Trường | Định dạng | Ý nghĩa | Ví dụ |
|---|---|---|---|
| `DXX` | `D01` .. `D44` | Mã định danh cuộc hội thoại (Dialogue ID) | `D01`, `D07`, `D24` |
| `YY` | `01`, `02`, `03`.. | Số thứ tự lượt thoại 2 chữ số (khớp với trường `idx` trong `turns`) | `01`, `02`, `10` |
| `<gender>` | `m` hoặc `f` | Giới tính người nói: `m` (Nam / Male), `f` (Nữ / Female) | `f`, `m` |
| `<region>` | `bac`, `trung`, `nam` | Phương ngữ / giọng vùng miền của người nói | `bac`, `trung`, `nam` |
| `<role>` | `customer` hoặc `agent` | Vai trò trong hội thoại: Khách hàng (`customer`) hoặc Nhân viên (`agent`) | `agent`, `customer` |

### Ví dụ minh họa:
- `D01_01_f_bac_agent.mp3` $\rightarrow$ Cuộc D01, lượt 1: Nhân viên Telesale (Nữ, giọng Bắc).
- `D01_02_f_bac_customer.mp3` $\rightarrow$ Cuộc D01, lượt 2: Khách hàng (Nữ, giọng Bắc).
- `D02_02_m_nam_customer.mp3` $\rightarrow$ Cuộc D02, lượt 2: Khách hàng (Nam, giọng Nam).
- *(Tùy chọn)* Nếu xuất file ghép toàn bộ cuộc hội thoại: `DXX_full.mp3` (VD: `D01_full.mp3`).

---

## 2. Nguyên tắc bất biến về giọng nói (Speaker Voice Consistency)

1. **Tính nhất quán trong 1 cuộc hội thoại (Intra-dialogue):**
   - **Bắt buộc:** Trong cùng một cuộc hội thoại, **1 giọng khách hàng duy nhất** và **1 giọng agent duy nhất** xuyên suốt từ lượt thoại đầu tiên đến lượt cuối cùng.
   - Tuyệt đối không thay đổi người thu âm hoặc thay đổi chất giọng cơ bản giữa chừng trong cùng một mã `DXX`.

2. **Tính nhất quán xuyên phiên đa kênh (Cross-session / Multi-session):**
   - Các cuộc hội thoại thuộc **cùng một khách hàng** (cùng scenario, cùng mã đơn hàng hoặc cùng số điện thoại) **BẮT BUỘC do CÙNG MỘT NGƯỜI THU ÂM** đóng vai Khách hàng để giữ nguyên âm sắc (timbre), cao độ và thói quen xưng hô.
   - *Ví dụ:* Chị Tâm khiếu nại giao trễ máy hút sữa ở `D07, D08` và sau đó gọi lại hủy đơn máy hâm sữa ở `D23, D24` phải là cùng một giọng nữ miền Trung, thể hiện đúng tâm lý sốt ruột, khó tính.

3. **Xử lý các ca đặc thù:**
   - **`D01` - `D02` (Cặp vợ chồng):** `D01` là người vợ (nữ giọng Bắc), `D02` là người chồng (nam giọng Nam) gọi lại chốt đơn. Người phụ trách cần chủ động đổi tông giọng nam/nữ rõ rệt hoặc kết hợp bạn diễn.
   - **`D25` - `D26` (Dùng chung số điện thoại - Shared Phone Ambiguity):** `D25` là Chị Ngọc (nữ miền Trung), `D26` là Anh Long (nam miền Nam). Người thu âm phải đổi chất giọng rõ ràng để mô phỏng chính xác trường hợp 2 người khác nhau dùng chung một số điện thoại.

---

## 3. Bảng phân chia công việc cho 2 người (Cân bằng tuyệt đối 50/50)

Toàn bộ 44 cuộc hội thoại được phân thành 2 phần cân bằng chính xác về số lượt thoại (**178 turns mỗi người**) và số từ (**~3.005 từ mỗi người**), đồng thời đóng gói trọn vẹn từng câu chuyện khách hàng.

### 👤 PHẦN 1: Người 1 phụ trách (22 Dialogues | 178 Turns | 3.006 Words)

> Tập trung vào các cụm: Chuỗi khiếu nại dài kỳ Chị Tâm (`D07-08-23-24`), chuỗi đổi giày RunLite (`D04-09-10`), và các case tư vấn máy lọc không khí.

| STT | Mã Dialogues | Số lượt | Số từ | Giọng Khách (Gender/Region) | Tóm tắt kịch bản khách hàng |
|:---:|---|:---:|:---:|:---:|---|
| 1 | **D01, D02** | 18 | 348 | Nữ (Bắc) $\rightarrow$ Nam (Nam) | Vợ hỏi máy lọc AirPure Y $\rightarrow$ chồng gọi lại sau 2 ngày chốt đơn COD. |
| 2 | **D03** | 9 | 157 | Nam (Trung) | Khách hỏi máy lọc nước Karofi 9 lõi, so sánh giá bên ngoài rẻ hơn. |
| 3 | **D04, D09, D10** | 23 | 430 | Nữ (Bắc) | Đơn giày OD521338: nhận giày chật $\rightarrow$ đổi size 41 $\rightarrow$ gọi lại đổi lên 43. |
| 4 | **D05, D06** | 16 | 284 | Nữ (Bắc) | Chị Hoa hỏi máy lọc AirPure Y $\rightarrow$ gọi lại chốt đơn, đổi địa chỉ nhận. |
| 5 | **D07, D08, D23, D24** | 32 | 551 | Nữ (Trung) | Đơn OD301177: Khiếu nại giao trễ máy hút sữa $\rightarrow$ bực bội gọi hủy đơn máy hâm sữa. |
| 6 | **D11, D12** | 16 | 257 | Nữ (Bắc) | Chị Hoa nhắn tin Zalo sóng yếu $\rightarrow$ gọi hotline tiếp nối tư vấn máy lọc. |
| 7 | **D15, D16** | 16 | 242 | Nam (Bắc) | Anh Minh hỏi máy lọc mini, sửa số điện thoại $\rightarrow$ gọi lại chốt giao cơ quan. |
| 8 | **D17, D18** | 16 | 252 | Nam (Nam) | Anh Dũng tìm máy dưới 3 triệu $\rightarrow$ gọi lại hỏi máy mini kiểm tra màu. |
| 9 | **D29, D30** | 16 | 261 | Nữ (Nam) | Chị Linh hỏi giày chạy ưu đãi RUN-10 $\rightarrow$ gọi lại hoãn mua vì hết khuyến mãi. |
| 10 | **D37, D38** | 16 | 224 | Nam (Nam) | Anh Hùng hỏi quạt đứng giá rẻ $\rightarrow$ liên hệ lại mua máy lọc AirPure X làm quà. |
| **Tổng** | **22 Cuộc gọi** | **178** | **3.006** | - | **Bảo toàn 100% ngữ cảnh đa phiên** |

---

### 👤 PHẦN 2: Người 2 phụ trách (22 Dialogues | 178 Turns | 3.005 Words)

> Tập trung vào các cụm: Chính sách bảo hành/đổi trả 14-30 ngày (`D41-42`), đơn hàng lớn trên 10 triệu (`D43-44`), ca dùng chung SĐT (`D25-26`), và các ca thắc mắc giá.

| STT | Mã Dialogues | Số lượt | Số từ | Giọng Khách (Gender/Region) | Tóm tắt kịch bản khách hàng |
|:---:|---|:---:|:---:|:---:|---|
| 1 | **D13, D14** | 16 | 265 | Nam (Trung) | Anh Tuấn so giá Karofi/Sunhouse $\rightarrow$ hỏi phí ship hàng cồng kềnh ngoài nội thành. |
| 2 | **D19, D20** | 16 | 236 | Nữ (Bắc) | Chị Vy hỏi thông tin $\rightarrow$ gọi lại xác nhận đúng mã AirPure Y mới đặt. |
| 3 | **D21, D22** | 16 | 250 | Nữ (Bắc) | Chị Mai đặt máy làm quà 20/10 $\rightarrow$ shop gọi báo không kịp lịch giao. |
| 4 | **D25, D26** | 16 | 262 | Nữ (Trung) & Nam (Nam) | Dùng chung SĐT: Chị Ngọc hỏi giá $\rightarrow$ Anh Long gọi tư vấn lắp đặt. |
| 5 | **D27, D28** | 16 | 294 | Nữ (Bắc) | Chị Thảo hỏi mua màng lọc cho máy cũ $\rightarrow$ đổi ý mua thêm máy lọc mới. |
| 6 | **D31, D32** | 16 | 263 | Nữ (Nam) | Chị Hương hỏi giày size 42 $\rightarrow$ gọi lại dừng đặt do người nhà đã mua. |
| 7 | **D33, D34** | 16 | 262 | Nam (Bắc) | Anh Nam khiếu nại giá hứa miệng Pro $\rightarrow$ gọi lại đòi áp giá tự khai. |
| 8 | **D35, D36** | 16 | 257 | Nữ (Nam) | Chị Trang cân nhắc 2 phương án $\rightarrow$ gọi lại chốt combo máy kèm 2 màng lọc. |
| 9 | **D39, D40** | 16 | 255 | Nữ (Bắc) | Chị Nga tìm máy có khóa trẻ em $\rightarrow$ gọi lại đòi đổi sang mẫu không khóa. |
| 10 | **D41, D42** | 16 | 302 | Nam (Trung) | Anh Sơn thắc mắc hạn đổi trả 14 ngày $\rightarrow$ hỏi quy định bảo hành lỗi NSX 30 ngày. |
| 11 | **D43, D44** | 18 | 359 | Nữ (Bắc) | Chị Phương mua 3 máy AirPure X $\rightarrow$ shop gọi lại báo quy định cọc đơn > 10 triệu. |
| **Tổng** | **22 Cuộc gọi** | **178** | **3.005** | - | **Bảo toàn 100% ngữ cảnh đa phiên** |

---

## 4. Hướng dẫn kỹ thuật phòng thu (Audio Technical Requirements)

1. **Định dạng file:**
   - Định dạng xuất: `.mp3` (hoặc `.wav` 16-bit PCM uncompressed nếu lưu raw).
   - Sample rate: **16,000 Hz (16 kHz)** hoặc **44,100 Hz (44.1 kHz)**.
   - Kênh âm thanh: **Mono** (1 channel).
2. **Cấu trúc thư mục lưu trữ khuyến nghị:**
   ```text
   audio/
   ├── part1/
   │   ├── D01/
   │   │   ├── D01_01_f_bac_agent.mp3
   │   │   ├── D01_02_f_bac_customer.mp3
   │   │   └── ...
   │   ├── D04/
   │   └── ...
   └── part2/
       ├── D13/
       ├── D43/
       └── ...
   ```
3. **Chất lượng âm thanh:**
   - Không bị rè (clipping), không vang (reverb quá mức).
   - Giữ nhịp nói tự nhiên như cuộc gọi điện thoại thực tế (có ngập ngừng nhẹ, từ đệm "dạ", "ừ" vừa phải theo đúng text trong transcript).
