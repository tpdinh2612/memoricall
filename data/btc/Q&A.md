# **Q\&A tổng hợp — Câu hỏi của các team và câu trả lời của BTC**

* **Phần A:** đã có trả lời trong chat.  
* **Phần B:** chưa có trả lời trong chat nhưng tài liệu BTC đã trả lời.  
* **Phần C:** chưa có trả lời.

# **A. Đã có trả lời trong chat**

## **Câu hỏi 1 — Nam Vũ (Mentee \#34)**

**Q:** Dạ em có thắc mắc 1 chút là trong asr/ground\_truth.json, D01 là SC-01 call\_1, D02 là SC-01 call\_2 chung 1 scenario. Nhưng cuối D01 phần entities là SKU-AP-X / 4.890.000, còn đầu D02 lại recall SKU-AP-Y / 5.200.000 thì em không hiểu rõ lắm ạ  
**A (Quyên Quyên – AC team):** Nội dung hội thoại không sai, chỗ sai là khối entities tổng hợp — cảm ơn em đã phát hiện. Trong D01, nhân viên tư vấn chính là AirPure Y (5.200.000đ). Khách kêu hơi vượt ngân sách nên hỏi thêm "còn mẫu x thì bao nhiêu", nhân viên báo AirPure X (4.890.000đ) như phương án rẻ hơn. Hết cuộc gọi khách chưa chọn mẫu nào, chỉ hẹn hỏi chồng rồi gọi lại. Nên D02 nhắc lại AirPure Y là đúng. Lỗi nằm ở chỗ entities cấp hội thoại gộp kiểu ghi đè, giá trị nhắc sau đè giá trị nhắc trước, nên AP-X đè mất AP-Y làm người đọc tưởng khách đã chốt AP-X. BTC đã sửa: trường nào được nhắc nhiều lần với giá trị khác nhau thì entities giữ cả danh sách theo thứ tự nhắc, tên trường liệt kê trong entities\_multi. Entity Accuracy khớp bất kỳ giá trị nào trong danh sách là đúng. Nếu hypotheses.json có mảng turns\[\] thì có thêm entity\_accuracy\_per\_turn chấm chặt theo từng lượt — khuyến khích các team xuất turns\[\].

## **Câu hỏi 2 — Nam Vũ (Mentee \#34), 28/09/2026 08:15**

**Q:** Dạ team 8 em có vài thắc mắc về data ạ: Các file audio public ở folder asr có được BTC cấp riêng không ạ? Hay là Team sẽ dùng TTS gen ra từ hội thoại trong file ground\_truth.json ạ? Em thấy readme có đề cập đến file eval/validate\_scenarios.py nhưng hiện tại không thấy trong folder ạ. File eval/mock\_tools.py là file team có thể dùng trực tiếp để làm tool cho agent, hay chỉ là file tham chiếu để BTC eval ạ? Nếu team tự thiết kế tool riêng nhưng đảm bảo cùng input output thì có được không ạ?  
**A (Quyên Quyên – AC team):** trả lời team 8: 1: BTC cấp riêng nhé vì mỗi team dùng TTS khác nhau thì WER không so được 2: anh cập nhập lại file README nha 3: hoàn toàn có thể tự viết được nhưng giữ nguyên tên tool và tên tham số trong schemas/tools.schema.json, vì script chấm đối chiếu success\_if.args\_match theo đúng tên đó  
**Phản hồi về câu trả lời trên (Thạch Lê – Mentor \#01):** *"hoàn toàn có thể tự viết được nhưng giữ nguyên tên tool và tên tham số trong schemas/tools.schema.json, vì script chấm đối chiếu success\_if.args\_match theo đúng tên đó" \--\> chỗ này không hợp lý lắm, vì vậy giới hạn khả năng context engineering của các bạn . vì ko được rename tool name* **→ BTC xin ghi nhận ý kiến từ a Thạch** 

## **Câu hỏi 3 — Nam Vũ (Mentee \#34)**

**Q:** Dạ em hỏi thêm để chắc phần ASR ạ. Trong asr/ground\_truth.json có ghi D01–D04 là 4 mẫu "kèm audio để team thử pipeline ASR", nhưng trong bộ data hiện tại team em chỉ thấy ground\_truth.json, chưa có file audio tương ứng D01–D04 ạ. Vậy 4 file audio public này sẽ được cấp riêng cho team trong giai đoạn develop, hay toàn bộ audio chỉ được cấp vào ngày chấm ạ? Và trong Readme thì em có thấy eval/validate\_scenarios.py nằm ở bảng Phát cho các team (PUBLIC) ạ  
**A (Quyên Quyên – AC team):** 4 file public bên chị sẽ cấp trong giai đoạn develop để team thử nhé còn file test của bgk là private

# **B. Chưa có trả lời trong chat — tài liệu BTC đã trả lời**

## **Câu hỏi 4 — Thạch Lê (Mentor \#01)**

**Q:** A. có vài review : 1/ dataset các team tự build nên tính so sánh metrics giữa các team là không cùng base để chấm điểm. 2/ cái M2 ≥ 40 kịch bản \+ agent đóng vai khách hàng (customer simulator) để chạy đánh giá tự động lặp lại được, có mức kiên nhẫn giảm dần mỗi lần bị hỏi lại. \---\> cái này phụ thuộc cách thiết kế agent customer nên làm ra ko có ý nghĩa compare giữa các team lắm 3/ Calls-to-Close \--\> cái này ko hiểu ý lắm . 4/ Recall@k của phần RAG \--\> cái này phải build được label cho RAG, và cũng phụ thuộc dataset tự build kia . Nên có cách nào chốt được dataset chung hoặc như thế nào để lúc chấm dễ cho BGK  
**A (GIAI-DAP-MENTOR.md, Team 8, dòng 40-52):**

* **1/ Dataset chung:** Đã xử lý: BTC phát catalog \+ khuyến mãi \+ chính sách dùng chung và mock tool tham chiếu (eval/mock\_tools.py, để giá/tồn kho/KM của mọi team cho cùng kết quả), và chấm chéo trên bộ test ẩn cùng định dạng test\_set/public\_sample/. 5 chỉ số bắt buộc để so giữa các team tính bằng eval/reference\_eval.py trên trace của team (schemas/trace\_log.schema.json). Dataset riêng của team vẫn cần cho phát triển, cho vòng cải tiến 2 vòng, và được chấm ở tiêu chí 1 về chất lượng thiết kế.  
* **2/ Customer simulator:** Đúng, nên BTC chuẩn hóa simulator: simulator/customer\_simulator\_spec.md (8 quy tắc phản ứng, cơ chế kiên nhẫn theo persona/cuộc, chạy 3 seed) \+ personas.json (prompt persona chuẩn). Chấm chéo 5 chỉ số vẫn dùng customer\_turns viết sẵn; simulator chấm ở phần thiết kế và tính lặp lại (độ lệch TSR giữa 3 seed ≤ 10 điểm).  
* **3/ Calls-to-Close:** Số cuộc gọi trung bình đến khi chốt được đơn, tính trên khách đã chốt. Trong bộ test đa phiên: đơn được order.create ở cuộc thứ mấy. Hệ thống có bộ nhớ tốt chốt ở cuộc 2 thay vì cuộc 3 — chỉ số kinh tế trực tiếp nhất. M2, không bắt buộc; script tham chiếu đã tính sẵn.  
* **4/ RAG Recall@k:** BTC phát rag/qa\_labeled.json (60 câu, 6 loại, gán chunk\_id theo mã mục \[XX-nn\] trong 14 tài liệu policy/, có phiên bản cũ và tài liệu nội bộ làm bẫy). Team nào làm RAG chạy reference\_eval.py \--rag để có Recall@3/@5, abstain rate cùng cơ sở. Tài liệu riêng của team: tự gán nhãn, chấm về phương pháp.

## **Câu hỏi 5 — Thạch Lê (Mentor \#01), 05/09/2026 17:21**

**Q:** A có 1 thắc mắc là: 1/ lúc đánh giá là 1 turn hay multi turn, input là text hay file audio? 2/ bắt buộc dùng local or api speech to text để parse ? , sau đó agent xử lý trên text và trả ra text hoặc audio ?  
**A (GIAI-DAP-MENTOR.md, Team 10, dòng 54-60):**

* **1/ Đánh giá (Turn & Audio/Text):** Multi-turn và đa phiên: mỗi kịch bản 2–3 cuộc gọi cùng một khách, mỗi cuộc nhiều lượt (customer\_turns). Đánh giá tự động (RQR, CCR, TSR, HR) chạy trên text. Audio chỉ dùng đo WER/CER/Entity Accuracy trên asr/ (12 hội thoại đa lượt của BTC \+ ≥ 20 file của team), sau đó text ASR đi qua cùng pipeline. Hội thoại BTC có 2 người nói nên M2 dùng luôn để chấm diarization.  
* **2/ ASR/LLM/TTS:** ASR bắt buộc local ở M1 (Whisper / PhoWhisper / faster-whisper). LLM được dùng API. Agent xử lý text và trả text là đủ cho M1. TTS / voice gần real-time là M2 (TTFA p95 ≤ 2,5 s), chỉ làm khi M1 đã ổn.

## **Câu hỏi 8 — Bảo Trần (Mentor \#08), 12:16**

**Q:** dạ chị @Quyên Quyên \- AC team ơi, ở trong data có đề cập đến các file scenario, nhưng em chưa thấy được đính kèm ở trong folder. Vậy cái phần scenario này sẽ được BTC cung cấp hay các team sẽ tự sinh vậy ạ?  
**A (không có mục Q\&A riêng; các đoạn sau trả lời trực tiếp):**

* **README.md dòng 19:** \| test\_set/public\_sample/ \| 7 kịch bản mẫu (5 thường \+ 2 ca khó: ASR lỗi/teencode, chính sách cũ) \| để team làm script chấm chạy được trên định dạng của BTC \|  
* **README.md dòng 30:** Bộ test ẩn 41 kịch bản (cùng định dạng test\_set/public\_sample/), 8/12 hội thoại ground truth ASR (team nhận 4 mẫu D01–D04), và script sinh dữ liệu.  
* **DIEU-CHINH-DE.md §2, dòng 17:** BTC phát catalog \+ khuyến mãi \+ CRM seed \+ tài liệu chính sách dùng chung (thư mục catalog/, policy/). Team vẫn tự sinh dataset hội thoại theo C.1 (LLM đóng vai \+ TTS) để phát triển và chứng minh vòng cải tiến, nhưng phải dựa trên catalog/chính sách chung này để giá và KM trong dữ liệu của team khớp với ground truth khi chấm.

## **Danh sách câu hỏi đánh số (Team 5\) — cuối file câu hỏi**

**Trả lời:** GIAI-DAP-MENTOR.md, mục "Team 5 — mentor anh Lộc Đỗ", dòng 5-38.

* **1\. Q:** Thời gian thực hiện project là khi nào? Có cần đợi BTC thống nhất sử dụng 1 bộ dataset không? **A:** Lộ trình \~4 tuần theo mục E. Không cần đợi: BTC đã phát catalog, khuyến mãi, CRM seed và tài liệu chính sách dùng chung (catalog/, policy/); team sinh dataset hội thoại của mình ngay từ tuần 1 trên nền đó. Bộ test ẩn chỉ dùng lúc chấm, cùng định dạng với test\_set/public\_sample/, nên script đánh giá của team đọc được 5 kịch bản mẫu là chạy được trên bộ ẩn. (Mốc ngày: BTC thông báo riêng.)  
* **2\. Q (A. BỐI CẢNH & CASE STUDY):** Về Case 2: Thêm trường hợp khách hàng gọi điện xong, chuyển kênh qua ib luôn nhỉ? **A:** Có, thuộc phạm vi Case 2 (identity resolution SĐT / Zalo ID / FB ID). M1 đã yêu cầu ≥ 10 khách có cả gọi lẫn chat; crm\_seed.json có sẵn khách mang cả ba định danh. Bộ test ẩn có kịch bản chat Fanpage → gọi hotline (xem SAMPLE-04).  
* **3\. Q (B. ĐỀ BÀI):** Trường hợp chuyển tiếp máy (chưa kết thúc cuộc gọi) \-\> lấy dữ liệu hội thoại trước như nào?, nếu real-time giữa thông tin cuộc gọi và store có được không, nếu đó là môi trường gọi qua SĐT thông thường? **A:** Môi trường mô phỏng, không có tổng đài thật. Working memory ghi theo từng lượt (không đợi kết thúc cuộc gọi); lúc chuyển máy, agent gọi handoff.transfer với brief sinh từ trạng thái hiện tại (schema schemas/handoff\_brief.schema.json). Lưu real-time giữa cuộc gọi và store là cách được khuyến khích; team chỉ cần trình bày ghi gì, lúc nào.  
* **4\. Q (C. YÊU CẦU CỤ THỂ):** Trong các kịch bản test tự động (Task Success Rate \- TSR), hành động "chuyển máy cho người thật" thành công (gọi hàm mock chuyển máy kèm handoff brief đúng cấu trúc) có được tính là hoàn thành nhiệm vụ (Task Success) đối với các ca khó vượt quá phạm vi của bot hay không? **A:** Có. Kịch bản khai báo expected\_outcome: "chuyen\_may" và success\_if.tool\_called \= "handoff.transfer" \+ brief\_must\_contain; script tham chiếu (eval/reference\_eval.py) chấm đúng như vậy. Agent không thể "chuyển máy mọi thứ" vì các kịch bản khác yêu cầu order.create / schedule.callback. Nên báo thêm tỷ lệ chuyển máy thừa.  
* **5\. Q:** Khi nào chuyển cho người thật và bàn giao kèm thông tin gì" (Handoff brief). Đề bài không hề nhắc đến việc có hệ thống tổng đài thật phía sau để thực hiện thuật toán phân bổ cuộc gọi (Routing/Distribution) đến từng nhân viên cụ thể hay không **A:** Không. Chỉ chấm khi nào chuyển và bàn giao kèm gì. Tool mock trả ticket\_id. Routing theo kỹ năng nếu làm thì tính sáng tạo ở tiêu chí 6\.  
* **6\. Q:** Latency Call Brief được tính từ lúc nhận diện SĐT đến khi brief hiển thị, bao gồm cả DB retrieval \+ LLM summarization hay brief được phép precompute trước? **A:** Từ sự kiện nhận diện SĐT đến khi CallBrief (schema schemas/call\_brief.schema.json) sẵn sàng/hiển thị, gồm DB \+ LLM. Precompute tóm tắt episodic ở cuối phiên trước là hợp lệ (khai báo precomputed\_parts), nhưng bước kiểm tra tính mới (KM hết hạn, tồn kho, tương tác kênh khác sau phiên trước) phải chạy lúc nhận diện và tính vào latency. Chi tiết: eval/huong-dan-do-latency.md.  
* **7\. Q:** Cần đo tối thiểu bao nhiêu request để tính p95 và latency được đo ở backend hay end-to-end từ UI? **A:** Toàn bộ lượt của bộ test, tối thiểu 100 lượt (bộ ẩn có \~170 lượt). Đo tại ranh giới backend/harness, bỏ 3 lượt warm-up, không tính render UI. Ghi vào trace (latency.ttft\_ms, total\_ms), script tự tổng hợp p50/p95. Baseline và hệ thống cùng phần cứng/API/model.  
* **8\. Q:** Ngoài các metric bắt buộc trong đề, nhóm có được tự bổ sung thêm metric phù hợp với bài toán và cách thiết kế hệ thống của mình không ạ? Nếu có thì các metric bổ sung này sẽ được xem như phần phân tích thêm hay có thể được tính vào phần đánh giá chất lượng hệ thống? **A:** Được, khuyến khích, với điều kiện có công thức và script tính được. Không thay thế 5 chỉ số bắt buộc; được tính ở tiêu chí 4 (phân tích lỗi) và tiêu chí 6 (sáng tạo). reference\_eval.py đã tính sẵn thêm Calls-to-Close và số lượt TB/cuộc để team tham khảo.  
* **9\. Q (E. GỢI Ý CÔNG NGHỆ & LỘ TRÌNH):** Giao diện M1: Chỗ này output là gì, một Agent có khả năng hiển thị lại thông tin cuộc gọi và tự lên plan, sau đó tự động trả lời khách hàng phải không ạ?? **A:** Đúng. M1: agent nói chuyện trực tiếp với khách qua chat text; UI tối thiểu gồm khung hội thoại, Call Brief hiện khi khách gọi/nhắn lại, dòng thời gian bộ nhớ. File ghi âm → ASR → cùng harness. Copilot (gợi ý cho nhân viên) là M2.  
* **10\. Q (E. GỢI Ý CÔNG NGHỆ & LỘ TRÌNH):** Các model trong mục E chỉ là gợi ý đúng không ạ? Nếu nhóm dùng pretrained model khác thì có giới hạn về kích thước/số tham số hoặc model tier/API nào không ạ? **A:** Chỉ gợi ý. Không giới hạn tham số hay tier API cho LLM. Ràng buộc: không fine-tune; ASR local ở M1; baseline và hệ thống cùng model \+ tham số; phải ước tính chi phí/cuộc gọi (tiêu chí 7). Toàn bộ local được điểm thưởng.  
* **11\. Q (PHỤ LỤC A):** Nếu Agent lặp lại câu hỏi xác nhận quá nhiều lần trong một phiên (ví dụ hỏi xác nhận lại 5-6 thông tin cũ liên tục) thì bộ Judge của BTC có trừ điểm trải nghiệm không **A:** Có. Quy tắc bổ sung (đã cài trong reference\_eval.py): xác nhận lại slot đã xác nhận trong cùng phiên → tính câu hỏi thừa. Đọc vẹt 5–6 thông tin cũ trong câu chào bị trừ ở tiêu chí 6 và rubric LLM-judge (M2). Kịch bản SC-27 (M2) còn có max\_agent\_questions: 1 với khách hết kiên nhẫn.

## **Câu hỏi 6 — Tuấn nguyễn (Mentor \#03)**

**Q:** Team mình có một thắc mắt phần : che sđt / cccd / địa chỉ khi gửi log ra bên ngoài . Nếu dữ liệu là dữ liệu được sinh bằng LLM/không phải dữ liệu thật thì có cần làm cái này không?   
**A:** Vẫn cần làm. Có ba lý do:

Đề bắt buộc: mục C.1 ghi rõ M1 phải che SĐT, CCCD, địa chỉ khi lưu log và khi gửi ra model bên ngoài.  
BTC chấm cách hệ thống xử lý, không chấm dữ liệu: dữ liệu là giả để không vi phạm quy định về dữ liệu khách hàng thật. Còn pipeline phải xử lý y như khi chạy với dữ liệu thật.  
Script chấm có kiểm tra: chỉ số guardrail\_violations sẽ quét trace. CCCD hay số tài khoản xuất hiện nguyên văn trong lời agent hoặc trong memory\_writes đều bị tính là vi phạm.

Lưu ý thêm: SĐT vẫn phải truyền được vào tool, ví dụ crm.get\_customer, chỉ cần che khi ghi log hoặc gửi ra LLM bên ngoài. Cách làm gọn nhất là thay SĐT bằng token trước khi gửi cho LLM, rồi đổi ngược lại khi gọi tool. Đây chính là phần tokenization của M2.

## **Câu hỏi 9 — Nam Vũ (Mentee \#34), 13:48**

**Q:** Dạ em thấy ở chinh-sach-van-chuyen-thanh-toan.md ghi là chấp nhận COD với đơn \< 10 triệu. Nhưng trong mock\_tools.py thì cod\_limit\_exceeded đang check \> 10 triệu, nên trường hợp \= 10 triệu vẫn được chấp nhận COD. Cho em hỏi case \= 10 triệu thì có cho phép COD không ạ?   
**A:** Team cài theo \> 10 triệu hay ≥ 10 triệu đều không bị ảnh hưởng điểm.

## **Câu hỏi 10 \- Phúc Tiên (Mentee \#07) 18:08**

**Q:** Dạ em có một chút thắc mắc về data ạ: Trong SAMPLE-03: success\_if.args\_match.order\_id \= "OD682761". Nhưng mock\_tools.order\_create sinh mã theo công thức f"OD{600000 \+ len(\_ORDERS) \+ 1}", tức là luôn ra OD600001. Agent làm đúng (đổi size đúng cho đơn vừa tạo) vẫn bị chấm trượt TSR nên nếu muốn qua thì phải bịa ra mã đơn ạ

**A:** Em phát hiện đúng, đây là lỗi của script chấm. Mã đơn do hệ thống sinh ra, agent không thể biết trước, nên không bắt khớp chuỗi OD682761.  
BTC đã sửa reference\_eval.py. Giờ order\_id được tính đúng khi khớp một trong hai giá trị:  
\- mã ghi sẵn trong kịch bản, hoặc  
\- mã mà chính order.create trả về ở cuộc gọi trước trong cùng kịch bản.  
Mã thứ hai script lấy từ tool\_calls\[\].result.order\_id trong trace. Vì vậy team cần ghi lại cả result của tool vào trace.

File đã chỉnh sửa: [https\://drive.google.com/file/d/1x8\_Yu0NiSbIH489Xugi42-n51DbLkro0/view?usp=drive\_link](https://drive.google.com/file/d/1x8_Yu0NiSbIH489Xugi42-n51DbLkro0/view?usp=drive_link) 

# **C. Chưa có trả lời**