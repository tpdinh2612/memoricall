# Streamlit + NeMo-Speech.cpp trên Oracle Cloud Always Free

## Luồng chạy

Browser ghi WAV 16 kHz bằng Streamlit → FastAPI `/turn/audio` → NeMo-Speech.cpp `POST /v1/audio/transcriptions` trên Oracle VM → transcript → agent/RAG/PostgreSQL → câu trả lời và log. Text đi thẳng qua `/turn/text`. Gemini/GPT được chọn trong sidebar; key chỉ đọc từ `.env` của backend, không gửi tới browser.

Giao diện MemoriCall hiển thị khách ở bên phải và agent ở bên trái. Số điện thoại khách là trường bắt buộc của API để tìm đúng Call Brief và lịch sử xuyên phiên; giao diện để trống mặc định, không dùng một số demo chung. Chế độ bộ nhớ và thông tin ASR nằm trong mục mở rộng; nhật ký xử lý và nút đánh giá lượt trả lời vẫn hiển thị. Streamlit là giao diện duy nhất; FastAPI chỉ cung cấp API và Streamlit đọc token phía server.

Checkpoint trong repo `models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo` là **NeMo `.nemo`**, không chạy trực tiếp trong NeMo-Speech.cpp. Cần chuyển sang GGUF bằng converter của NVIDIA và kiểm tra transcript tiếng Việt trên VM trước khi coi ASR hoạt động. Model Parakeet TDT v3 có sẵn của NeMo-Speech.cpp chỉ hỗ trợ 25 ngôn ngữ châu Âu; Parakeet CTC 1.1B có sẵn là tiếng Anh, nên không thay bằng hai model này cho demo tiếng Việt.

## 1. Tạo VM Oracle

Tạo VM `VM.Standard.A1.Flex` Ubuntu ARM64 trong home region, chọn **Always Free**, tối đa 2 OCPU / 12 GB RAM cho tenancy Always Free theo tài liệu Oracle hiện tại. Giữ port 8080 đóng trên Internet; chỉ cần SSH port 22. Oracle có thể hết capacity theo vùng. CPU inference có thể chậm; đây là hướng dẫn triển khai, chưa phải số đo latency/độ chính xác.

## 2. Cài runtime và chuyển model trên VM

Trên Windows, chuyển checkpoint sẵn có từ repo lên VM (đổi `VM_IP` và đường dẫn key SSH):

```powershell
scp -i C:\path\to\oracle.key .\models\parakeet-ctc-0.6b-Vietnamese\parakeet-ctc-0.6b-vi.nemo ubuntu@VM_IP:~/parakeet-vi.nemo
```

SSH vào VM rồi chạy **từng lệnh** sau. Kiểm tra [hướng dẫn cài đặt](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/main/docs/install.md) và script của NVIDIA trước khi thực thi trên VM:

```bash
sudo apt update
sudo apt install -y git curl python3-venv
curl -fsSL https://github.com/NVIDIA/NeMo-Speech.cpp/raw/main/scripts/install.sh | sh -s -- --backend cpu
export PATH="$HOME/.local/bin:$PATH"
nemo-speech --version
git clone https://github.com/NVIDIA/NeMo-Speech.cpp.git
cd NeMo-Speech.cpp
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python convert_model.py ~/parakeet-vi.nemo --outfile ~/parakeet-vi.q8_0.gguf --outtype q8_0
deactivate
```

Converter hỗ trợ `.nemo` và ASR CTC nói chung, nhưng checkpoint tiếng Việt **chưa được chuyển và kiểm tra trên VM này**. Nếu conversion hoặc nạp model lỗi, cần xử lý lỗi cụ thể trước khi bật backend remote. Không đổi ngầm sang model tiếng Anh.

Khởi động thử NeMo-Speech.cpp **chỉ trên loopback** của VM:

```bash
nemo-speech serve --asr-model "$HOME/parakeet-vi.q8_0.gguf" --host 127.0.0.1 --port 8080 --no-ui
```

Ở terminal SSH khác trên VM, kiểm tra `curl http://127.0.0.1:8080/ready` và `curl http://127.0.0.1:8080/v1/models`. Chép một WAV tiếng Việt thật lên VM rồi thử lệnh dưới (đổi tên file); nghe/đối chiếu transcript trước khi dùng trong agent. API nhận multipart field `file`, `language=vi`, trả JSON `{"text":"..."}`.

```bash
curl -sS http://127.0.0.1:8080/v1/audio/transcriptions -F file=@sample-vi.wav -F language=vi
```

Sau khi thử thành công, dừng lệnh chạy thử và tạo service để ASR tự chạy khi VM khởi động (ví dụ VM dùng user `ubuntu`):

```bash
sudo tee /etc/systemd/system/nemo-speech-asr.service >/dev/null <<'EOF'
[Unit]
Description=NeMo-Speech.cpp Vietnamese Parakeet ASR
After=network-online.target

[Service]
User=ubuntu
Environment=HOME=/home/ubuntu
ExecStart=/home/ubuntu/.local/bin/nemo-speech serve --asr-model /home/ubuntu/parakeet-vi.q8_0.gguf --host 127.0.0.1 --port 8080 --no-ui
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now nemo-speech-asr
sudo systemctl status nemo-speech-asr
```

## 3. Nối máy Windows bằng SSH tunnel

Mở terminal PowerShell riêng và giữ tunnel hoạt động:

```powershell
ssh -i C:\path\to\oracle.key -N -L 8080:127.0.0.1:8080 ubuntu@VM_IP
```

Thêm vào `.env` **trên máy chạy FastAPI và Streamlit**:

```dotenv
ASR_BACKEND=nemo_speech_cpp
NEMO_SPEECH_CPP_URL=http://127.0.0.1:8080
NEMO_SPEECH_CPP_MODEL=
```

Để trống `NEMO_SPEECH_CPP_MODEL`: NeMo-Speech.cpp dùng model ASR duy nhất đang nạp. Nếu cấu hình model ID, lấy đúng ID từ `/v1/models`. Backend chỉ chấp nhận HTTP trên loopback; URL từ xa phải dùng HTTPS. Tunnel tránh mở API ASR ra Internet. Khởi động lại FastAPI sau khi sửa `.env`, rồi chạy Streamlit theo [README.md](../../README.md#chạy-agent-live). `AGENT_API_TOKEN` vẫn được cấu hình trong `.env` của máy chủ và Streamlit gửi tới FastAPI ở localhost; web không hỏi người dùng nhập token/key.

## Giới hạn đã biết

- Streamlit ghi âm sau khi bấm dừng và gửi cả WAV; đây là lượt thoại theo lần ghi, chưa phải streaming ASR, VAD hay full-duplex.
- Agent log chỉ hiển thị giai đoạn thực thi, tên công cụ và trạng thái an toàn; không hiển thị chain-of-thought, raw context khách hoặc key.
- Chưa có VM/endpoint Oracle để đo chuyển đổi GGUF, tốc độ CPU và transcript thật. Chỉ bật `ASR_BACKEND=nemo_speech_cpp` sau khi `/ready`, `/v1/models` và mẫu WAV tiếng Việt đều đạt.

Nguồn: [NeMo-Speech.cpp API](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/main/docs/api.md), [ASR model/conversion](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/main/docs/asr/models.md), [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).
