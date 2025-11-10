

###  Xây dựng Bot Giao dịch Lưới Tin cậy cho Binance**

**1. Mô tả Dự án**

Xây dựng một chương trình bot giao dịch tự động, tin cậy (robust) cho sàn Binance Spot. Bot sẽ triển khai chiến lược Grid Trading, được hỗ trợ bởi một module quét thị trường tự động và một hệ thống quản lý rủi ro động. Mục tiêu là tạo ra một công cụ cấp sản xuất, có khả năng hoạt động ổn định 24/7, xử lý lỗi tốt, và bảo mật, được quản lý hoàn toàn qua giao diện dòng lệnh (CLI) và file cấu hình.

**2. Triết lý Thiết kế**

*   **An toàn là trên hết (Safety-First):** Mọi quyết định thiết kế đều ưu tiên bảo toàn vốn thông qua các cơ chế quản lý rủi ro nghiêm ngặt.
*   **Tin cậy và Bền bỉ (Robust & Resilient):** Bot phải có khả năng xử lý các lỗi không mong muốn (lỗi mạng, lỗi API) và tự khôi phục trạng thái khi có thể.
*   **Dựa trên Dữ liệu (Data-Driven):** Các quyết định giao dịch và lựa chọn thị trường phải dựa trên phân tích kỹ thuật định lượng, không phải cảm tính.
*   **Bảo mật (Secure):** Các thông tin nhạy cảm như API key phải được xử lý một cách an toàn.

**3. Yêu cầu Kỹ thuật (Technical Requirements)**

*   **Ngôn ngữ & Thư viện:** Python 3, `python-binance`, `configparser`, `pandas`, `pandas_ta`, `logging`.
*   **Giao diện & Lưu trữ:**
    *   Giao diện: Hoàn toàn trên giao diện dòng lệnh (CLI).
    *   Lưu trữ Cấu hình: File `config.ini`.
    *   Lưu trữ Trạng thái: File `state.json` để lưu các lệnh đang mở và trạng thái hoạt động, cho phép khôi phục sau khi khởi động lại.
*   **Logging:** Sử dụng module `logging` của Python để ghi lại tất cả các hoạt động, giao dịch, cảnh báo và lỗi vào một file log (ví dụ: `bot.log`) với các cấp độ chi tiết (INFO, WARNING, ERROR).
*   **Xử lý Lỗi Nâng cao:**
    *   Tích hợp `timeout` cho tất cả các lệnh gọi API tới Binance.
    *   Tích hợp cơ chế thử lại (retry mechanism) với thời gian chờ tăng dần cho các lỗi mạng hoặc lỗi tạm thời từ API.
*   **Bảo mật:** Bot **phải** đọc API key và Secret Key từ **biến môi trường hệ thống (environment variables)**, không được lưu trữ dưới dạng văn bản thuần trong file cấu hình.
*   **Triển khai:** Bot phải được thiết kế để chạy 24/7 trên một máy chủ ảo (VPS), khuyến nghị sử dụng các công cụ quản lý tiến trình như `screen`, `tmux` hoặc `systemd`.

**4. Yêu cầu về Chiến lược & Đầu tư (Strategy & Investment Requirements)**

*   **Quản lý Rủi ro Động (Dynamic Risk Management):**
    *   **Stop-Loss Động:** Cung cấp tùy chọn sử dụng stop-loss dựa trên chỉ báo ATR (ví dụ: `stop_loss_price = lower_bound - 2 * ATR`) bên cạnh mức giá cố định.
    *   **Quản lý Vốn (Position Sizing):** Số lượng cho mỗi lệnh (`quantity_per_order`) phải được tính toán tự động dựa trên tổng vốn và mức rủi ro cho phép trên mỗi lệnh do người dùng xác định (ví dụ: mỗi lệnh không rủi ro quá 0.5% tổng vốn).
    *   **Giới hạn Thua lỗ Tối đa (Max Drawdown):** Bot sẽ tự động dừng, hủy lệnh và thoát tất cả vị thế nếu tổng thua lỗ của phiên làm việc vượt quá một ngưỡng phần trăm (`max_drawdown_percent`) được định sẵn.
*   **Kiểm thử và Phân tích:**
    *   **Module Backtesting:** Bot phải có một chế độ `BACKTEST` riêng biệt, cho phép người dùng kiểm tra hiệu quả của các tham số chiến lược trên dữ liệu lịch sử trước khi chạy live.
    *   **Báo cáo Hiệu suất:** Khi dừng, bot sẽ in ra và ghi vào log một bản tóm tắt hiệu suất: tổng PnL (Lợi nhuận/Thua lỗ), tổng phí giao dịch, số lượng giao dịch, tỷ lệ thắng, và PnL trung bình mỗi giao dịch.

**5. Chức năng Chi tiết (Detailed Functionalities)**

---

#### **Module 1: Quét Thị trường & Phân tích (Market Scanner)**

*   **Mục đích:** Tìm ra các cặp giao dịch đang trong giai đoạn đi ngang, phù hợp nhất cho chiến lược Grid.
*   **Logic:**
    1.  Lấy danh sách các cặp `USDT` từ Binance.
    2.  Lọc sơ bộ theo khối lượng giao dịch 24h.
    3.  Với mỗi cặp còn lại, lấy dữ liệu nến lịch sử và tính toán các chỉ báo ADX, ATR.
    4.  Áp dụng bộ lọc xu hướng (ADX) và biến động (ATR).
    5.  Xếp hạng các cặp phù hợp dựa trên một công thức rõ ràng (ưu tiên ADX thấp, ATR vừa phải).
*   **Đầu ra:** Trả về Top 3 cặp giao dịch tiềm năng nhất, kèm theo **đề xuất** về các thông số `lower_bound`, `upper_bound`, và `stop_loss_price` dựa trên phân tích kỹ thuật (ví dụ: các mức hỗ trợ/kháng cự gần nhất).

---

#### **Module 2: Giao dịch Lưới & Quản lý Rủi ro (Grid Trading Core)**

*   **Khởi tạo:**
    1.  Đọc API key từ biến môi trường.
    2.  Tải trạng thái từ file `state.json` nếu tồn tại để khôi phục các lệnh đang theo dõi.
    3.  Xác minh số dư tài khoản đủ để thực hiện chiến lược.
    4.  Hủy các lệnh "mồ côi" không thuộc về phiên làm việc hiện tại.
*   **Vòng lặp Giao dịch Chính (Main Loop):**
    1.  **Ưu tiên Kiểm tra Điều kiện Dừng:** Trong mỗi vòng lặp, kiểm tra THEO THỨ TỰ sau:
        a.  Tín hiệu dừng thủ công (`stop.txt` hoặc `Ctrl+C`).
        b.  Giá có vi phạm ngưỡng `stop_loss_price` không?
        c.  Tổng thua lỗ có vượt `max_drawdown_percent` không?
        *Nếu bất kỳ điều kiện nào đúng, bắt đầu quy trình Dừng An toàn.*
    2.  **Kiểm tra Trạng thái Lệnh:** Lấy trạng thái các lệnh đang mở từ Binance.
    3.  **Xử lý Lệnh đã khớp:**
        *   Nếu một lệnh `BUY` khớp (toàn bộ hoặc một phần): Ghi log, cập nhật PnL (tính cả phí), và đặt lệnh `SELL` tương ứng ở lưới trên.
        *   Nếu một lệnh `SELL` khớp: Ghi log, cập nhật PnL (tính cả phí), và đặt lệnh `BUY` tương ứng ở lưới dưới.
    4.  Cập nhật trạng thái hiện tại vào file `state.json`.
    5.  Tạm dừng (sleep) một khoảng thời gian hợp lý để tránh quá tải API.
*   **Dừng An toàn (Graceful Shutdown):**
    1.  Thoát khỏi vòng lặp chính.
    2.  Hủy tất cả các lệnh đang mở trên sàn.
    3.  Lưu trạng thái cuối cùng và tính toán báo cáo hiệu suất.
    4.  In báo cáo ra console và ghi vào log.
    5.  Kết thúc chương trình.

---

**6. File Cấu hình (`config.ini`) - Ví dụ**

```ini
[main]
# Chế độ hoạt động: LIVE, BACKTEST
mode = LIVE
# Cặp giao dịch: AUTO hoặc một cặp cụ thể (ví dụ: BTCUSDT)
trading_pair = AUTO

[scanner]
# Cài đặt cho Module Quét thị trường
min_24h_volume_usdt = 50000000
adx_threshold = 25
min_atr_percent = 1
max_atr_percent = 8
candle_timeframe = 4h
candle_limit = 100

[grid]
# Các thông số này sẽ được sử dụng nếu ở chế độ MANUAL,
# hoặc có thể được ghi đè bởi đề xuất của Scanner ở chế độ AUTO.
lower_bound = 0
upper_bound = 0
grid_count = 30

[risk_management]
# Vốn tổng dành cho bot (đơn vị: USDT) để tính toán số lượng mỗi lệnh
total_capital = 1000
# Rủi ro cho phép trên tổng vốn cho mỗi lệnh mua (ví dụ: 0.5%)
risk_per_trade_percent = 0.5

# Giới hạn thua lỗ tối đa cho toàn bộ phiên. Bot sẽ tự dừng nếu vượt quá.
max_drawdown_percent = 10

# Loại stop-loss: FIXED (giá cố định) hoặc DYNAMIC (dựa trên ATR)
stop_loss_type = DYNAMIC
# Giá trị cho stop-loss: là một mức giá nếu type=FIXED, hoặc là hệ số nhân ATR nếu type=DYNAMIC (ví dụ: 2.0_ATR)
stop_loss_value = 2.0

# Tùy chọn có tự động dừng và chốt lời khi giá phá vỡ lên trên hay không
take_profit_on_breakout = True
```