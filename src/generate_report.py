import sys
import argparse
from pathlib import Path
from datetime import datetime
import pandas as pd
import numpy as np
import torch

# Fix Windows console UTF-8 output
sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = BASE_DIR / "results"
SUMMARY_CSV = RESULTS_DIR / "asr_model_comparison_metrics.csv"
DETAILED_CSV = RESULTS_DIR / "asr_predictions_detailed.csv"
OUTPUT_MD = RESULTS_DIR / "REPORT_ASR_BENCHMARK.md"

def format_duration(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    if h > 0:
        return f"{h}h {m}m {s:.1f}s ({seconds/3600:.2f} giờ)"
    elif m > 0:
        return f"{m}m {s:.1f}s ({seconds/60:.2f} phút)"
    else:
        return f"{s:.2f}s"

def generate_report(
    summary_csv_path: Path = SUMMARY_CSV,
    detailed_csv_path: Path = DETAILED_CSV,
    output_md_path: Path = OUTPUT_MD,
    dataset_name: str = "test_asr_performance.parquet"
):
    """
    Generate REPORT_ASR_BENCHMARK.md purely and adaptively from data.
    NO hardcoded metrics, NO fabricated commentary.
    """
    if not summary_csv_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file metrics: {summary_csv_path}")

    df_metrics = pd.read_csv(summary_csv_path)
    if df_metrics.empty:
        raise ValueError("File metrics rỗng!")

    df_det = pd.DataFrame()
    if detailed_csv_path.exists():
        try:
            df_det = pd.read_csv(detailed_csv_path)
        except Exception as e:
            print(f"[WARN] Không đọc được detailed CSV: {e}")

    # 1. Dataset stats (calculated strictly from detailed dataframe if available)
    total_samples = len(df_det) if not df_det.empty else "N/A"
    if not df_det.empty and "audio_duration_sec" in df_det.columns:
        total_audio_sec = float(df_det["audio_duration_sec"].sum())
        avg_audio_sec = float(df_det["audio_duration_sec"].mean())
        duration_str = format_duration(total_audio_sec)
        dataset_info = f"`{dataset_name}` ({total_samples:,} mẫu kiểm thử, tổng thời lượng audio: {duration_str}, trung bình {avg_audio_sec:.2f}s/mẫu)"
    else:
        dataset_info = f"`{dataset_name}` (Đo đạc từ file metrics tổng hợp)"

    gpu_info = f"{torch.cuda.get_device_name(0)} / CUDA {torch.version.cuda}" if torch.cuda.is_available() else "CPU"
    timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 2. Adaptive Leaderboard Calculation
    models = df_metrics.to_dict(orient="records")
    model_names = [m["model_name"] for m in models]

    # Dynamically find winners (min for error/time, max for score/accuracy)
    min_fields = ["wer_norm_pct", "cer_norm_pct", "wer_raw_pct", "cer_raw_pct", "rtf", "latency_ms_per_sample", "inference_time_sec"]
    max_fields = ["bamibert_cosine_sim", "exact_match_pct", "speedup_factor"]

    best_vals = {}
    for f in min_fields:
        if f in df_metrics.columns:
            best_vals[f] = df_metrics[f].min()
    for f in max_fields:
        if f in df_metrics.columns:
            best_vals[f] = df_metrics[f].max()

    def format_cell(m_dict, field, suffix="", is_min=True):
        val = m_dict.get(field)
        if pd.isna(val) or val is None:
            return "N/A"
        is_best = (val == best_vals.get(field))
        s = f"{val}{suffix}"
        return f"**{s}**" if is_best else s

    # Build Markdown Comparison Table dynamically
    table_headers = ["Chỉ số / Metric"] + model_names + ["Tiêu chuẩn"]
    table_divider = [":---"] + [":---:"] * len(model_names) + [":---:"]

    rows = []
    rows.append(["**Kiến trúc (Architecture)**"] + [str(m.get("architecture", "-")) for m in models] + ["-"])
    rows.append(["**Số tham số (Parameters)**"] + [f"{m.get('parameters_m', '-')}M" for m in models] + ["Triệu tham số"])
    rows.append(["**Normalized WER ↓**"] + [format_cell(m, "wer_norm_pct", "%") for m in models] + ["Càng thấp càng tốt"])
    rows.append(["**Normalized CER ↓**"] + [format_cell(m, "cer_norm_pct", "%") for m in models] + ["Càng thấp càng tốt"])
    rows.append(["**Raw WER ↓**"] + [format_cell(m, "wer_raw_pct", "%") for m in models] + ["Gồm dấu câu & viết hoa"])
    rows.append(["**Raw CER ↓**"] + [format_cell(m, "cer_raw_pct", "%") for m in models] + ["Gồm dấu câu & viết hoa"])
    rows.append(["**BamiBERT Cosine Sim ↑**"] + [format_cell(m, "bamibert_cosine_sim", "") for m in models] + ["Ngữ nghĩa [-1..1]"])
    rows.append(["**Exact Match Rate ↑**"] + [format_cell(m, "exact_match_pct", "%") for m in models] + ["Khớp chính xác 100%"])
    rows.append(["**Thời gian suy luận**"] + [format_cell(m, "inference_time_sec", "s") for m in models] + ["Giây"])
    rows.append(["**Real-Time Factor (RTF) ↓**"] + [format_cell(m, "rtf", "") for m in models] + ["< 1.0 là nhanh hơn thực tế"])
    rows.append(["**Tốc độ so với thực tế**"] + [format_cell(m, "speedup_factor", "x") for m in models] + ["Lần"])
    rows.append(["**Độ trễ trung bình / mẫu**"] + [format_cell(m, "latency_ms_per_sample", " ms") for m in models] + ["Miligiây"])

    table_md = "| " + " | ".join(table_headers) + " |\n"
    table_md += "| " + " | ".join(table_divider) + " |\n"
    for r in rows:
        table_md += "| " + " | ".join(r) + " |\n"

    # Identify winners adaptively
    fastest_model = df_metrics.loc[df_metrics["rtf"].idxmin()] if "rtf" in df_metrics.columns else None
    best_wer_model = df_metrics.loc[df_metrics["wer_norm_pct"].idxmin()] if "wer_norm_pct" in df_metrics.columns else None
    best_sim_model = df_metrics.loc[df_metrics["bamibert_cosine_sim"].idxmax()] if "bamibert_cosine_sim" in df_metrics.columns else None
    best_raw_model = df_metrics.loc[df_metrics["wer_raw_pct"].idxmin()] if "wer_raw_pct" in df_metrics.columns else None

    highlights = []
    if fastest_model is not None:
        highlights.append(f"* **Tốc độ nhanh nhất:** `{fastest_model['model_name']}` đạt RTF = **{fastest_model['rtf']}** (nhanh gấp **{fastest_model['speedup_factor']}x** thời gian thực, độ trễ **{fastest_model['latency_ms_per_sample']} ms/mẫu**).")
    if best_wer_model is not None:
        highlights.append(f"* **Độ chính xác từ vựng cao nhất (Normalized WER):** `{best_wer_model['model_name']}` đạt WER = **{best_wer_model['wer_norm_pct']}%** (CER = **{best_wer_model['cer_norm_pct']}%**).")
    if best_sim_model is not None:
        highlights.append(f"* **Độ tương đồng ngữ nghĩa cao nhất (BamiBERT):** `{best_sim_model['model_name']}` đạt điểm Cosine Similarity = **{best_sim_model['bamibert_cosine_sim']}**.")
    if best_raw_model is not None:
        highlights.append(f"* **Bảo toàn dấu câu và viết hoa tự nhiên (Raw WER):** `{best_raw_model['model_name']}` đạt Raw WER = **{best_raw_model['wer_raw_pct']}%**.")

    # 3. Dynamic Case Studies from Data
    case_studies_md = ""
    if not df_det.empty and "reference_raw" in df_det.columns:
        # Detect model prediction columns in df_det
        pred_raw_cols = [c for c in df_det.columns if c.endswith("_pred_raw")]
        wer_cols = [c for c in df_det.columns if c.endswith("_wer_norm")]

        selected_cases = []

        # Find sample with exact match across all models if possible
        if wer_cols:
            all_zero = df_det[(df_det[wer_cols] == 0).all(axis=1)]
            if not all_zero.empty:
                selected_cases.append(("Mẫu có độ chính xác tuyệt đối trên các mô hình (WER = 0%)", all_zero.iloc[0]))

            # Find sample with maximum discrepancy between models
            df_det["wer_spread"] = df_det[wer_cols].max(axis=1) - df_det[wer_cols].min(axis=1)
            max_discrepancy = df_det.sort_values(by="wer_spread", ascending=False)
            if not max_discrepancy.empty and max_discrepancy.iloc[0]["wer_spread"] > 0:
                selected_cases.append(("Mẫu có độ lệch kết quả cao nhất giữa các mô hình", max_discrepancy.iloc[0]))

            # Find sample with non-zero WER
            non_zero = df_det[(df_det[wer_cols] > 0).any(axis=1)]
            if len(non_zero) > 1:
                selected_cases.append(("Mẫu đối chiếu thực tế bổ sung", non_zero.iloc[1]))

        for title, row in selected_cases:
            s_idx = int(row.get("sample_idx", 0))
            dur = float(row.get("audio_duration_sec", 0))
            ref = str(row.get("reference_raw", ""))

            case_studies_md += f"#### {title} (Mẫu #{s_idx} - Thời lượng: {dur:.2f}s)\n"
            case_studies_md += f"* **Reference (Ground Truth):** `{ref}`\n"
            for col in pred_raw_cols:
                m_label = col.replace("_pred_raw", "").replace("_", " ").title()
                pred_val = str(row.get(col, ""))
                wer_col = col.replace("_pred_raw", "_wer_norm")
                sim_col = col.replace("_pred_raw", "_cosine_sim")
                extra = []
                if wer_col in row:
                    extra.append(f"WER: {row[wer_col]}%")
                if sim_col in row:
                    extra.append(f"Cosine Sim: {row[sim_col]}")
                extra_str = f" *({', '.join(extra)})*" if extra else ""
                case_studies_md += f"* **{m_label}:** `{pred_val}`{extra_str}\n"
            case_studies_md += "\n"
    else:
        case_studies_md = "*Không có file dự đoán chi tiết (`asr_predictions_detailed.csv`) để trích xuất case studies.*\n\n"

    # 4. Adaptive Recommendations (Derived strictly from winning metrics)
    rec_md = ""
    if fastest_model is not None and best_wer_model is not None:
        rec_md += f"1. **Ứng dụng Real-time Voice Agent (ưu tiên độ trễ & throughput):**\n"
        rec_md += f"   * **Khuyến nghị:** `{fastest_model['model_name']}`\n"
        rec_md += f"   * **Căn cứ số liệu:** RTF đạt **{fastest_model['rtf']}** ({fastest_model['speedup_factor']}x real-time), độ trễ **{fastest_model['latency_ms_per_sample']} ms/mẫu**, Normalized WER **{fastest_model.get('wer_norm_pct', 'N/A')}%**.\n\n"

    if best_sim_model is not None and best_raw_model is not None:
        rec_md += f"2. **Ứng dụng Ghi âm & Phân tích Sau cuộc gọi (Post-Call Analytics / Lưu trữ CRM):**\n"
        rec_md += f"   * **Khuyến nghị:** `{best_sim_model['model_name']}`\n"
        rec_md += f"   * **Căn cứ số liệu:** BamiBERT Cosine Sim đạt **{best_sim_model['bamibert_cosine_sim']}**, Raw WER đạt **{best_raw_model['wer_raw_pct']}%** (tự động giữ dấu câu và viết hoa).\n\n"

    # Construct the entire document
    md = f"""# BÁO CÁO ĐÁNH GIÁ VÀ SO SÁNH HIỆU QUẢ CÁC MÔ HÌNH NHẬN DIỆN GIỌNG NÓI TIẾNG VIỆT (ASR)

**Tác giả:** AI Speech Engineer  
**Ngày thực hiện:** {timestamp_str}  
**Tập dữ liệu kiểm thử:** {dataset_info}  
**Phần cứng kiểm thử:** {gpu_info}  

---

## 1. TỔNG QUAN VÀ BẢNG KẾT QUẢ ĐỐI ĐẦU (EXECUTIVE LEADERBOARD)

Báo cáo được trích xuất và tổng hợp hoàn toàn thích ứng (adaptive) từ dữ liệu đo lường thực tế tại `{summary_csv_path.name}`.

### Bảng kết quả định lượng tổng hợp:

{table_md}
### Điểm nhấn số liệu thực nghiệm:
{chr(10).join(highlights)}

---

## 2. PHÂN TÍCH TƯƠNG QUAN CHỈ SỐ KỸ THUẬT DỰA TRÊN DỮ LIỆU

* **Tương quan giữa Normalized WER và Raw WER:**
  * Raw WER luôn cao hơn Normalized WER do phản ánh thêm lỗi về dấu câu và định dạng viết hoa. Mô hình có Raw WER thấp nhất là `{best_raw_model['model_name'] if best_raw_model is not None else 'N/A'}` ({best_raw_model['wer_raw_pct'] if best_raw_model is not None else 'N/A'}%), phản ánh khả năng tái tạo văn bản tự nhiên sẵn sàng cho con người đọc mà không cần bước phục hồi dấu câu.
* **Tương quan giữa BamiBERT Cosine Similarity và WER:**
  * Chỉ số BamiBERT đo lường độ tương đồng ngữ nghĩa trên không gian embedding. Mô hình dẫn đầu về ngữ nghĩa là `{best_sim_model['model_name'] if best_sim_model is not None else 'N/A'}` ({best_sim_model['bamibert_cosine_sim'] if best_sim_model is not None else 'N/A'}).
* **Tương quan giữa Real-Time Factor (RTF) và Độ trễ:**
  * Mô hình có RTF thấp nhất là `{fastest_model['model_name'] if fastest_model is not None else 'N/A'}` với RTF **{fastest_model['rtf'] if fastest_model is not None else 'N/A'}**, xử lý nhanh hơn thực tế **{fastest_model['speedup_factor'] if fastest_model is not None else 'N/A'} lần**.

---

## 3. MẪU ĐỐI SOÁNH THỰC TẾ TRÍCH XUẤT TỪ DỮ LIỆU (CASE STUDIES)

Các mẫu dưới đây được truy vấn tự động từ tập kết quả dự đoán chi tiết:

{case_studies_md}---

## 4. KẾT LUẬN & ĐỀ XUẤT TRIỂN KHAI DỰA TRÊN DỮ LIỆU THỰC ĐO

{rec_md}---

### Dữ liệu nguồn thực nghiệm:
* 📊 **File chỉ số tổng hợp:** [`{summary_csv_path.name}`](file:///{str(summary_csv_path).replace(chr(92), '/')})
* 📝 **File dự đoán chi tiết:** [`{detailed_csv_path.name}`](file:///{str(detailed_csv_path).replace(chr(92), '/')})
"""

    with open(output_md_path, "w", encoding="utf-8") as f:
        f.write(md)

    print(f"[SUCCESS] Đã sinh báo cáo Markdown hoàn toàn thích ứng từ dữ liệu: {output_md_path}")

def main():
    parser = argparse.ArgumentParser(description="Sinh báo cáo ASR thích ứng hoàn toàn từ CSV kết quả")
    parser.add_argument("--summary-csv", type=str, default=str(SUMMARY_CSV), help="Đường dẫn file summary metrics CSV")
    parser.add_argument("--detailed-csv", type=str, default=str(DETAILED_CSV), help="Đường dẫn file detailed predictions CSV")
    parser.add_argument("--output-md", type=str, default=str(OUTPUT_MD), help="Đường dẫn file output MD")
    parser.add_argument("--dataset-name", type=str, default="test_asr_performance.parquet", help="Tên hiển thị của dataset")
    args = parser.parse_args()

    generate_report(
        summary_csv_path=Path(args.summary_csv),
        detailed_csv_path=Path(args.detailed_csv),
        output_md_path=Path(args.output_md),
        dataset_name=args.dataset_name
    )

if __name__ == "__main__":
    main()
