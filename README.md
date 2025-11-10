# Grid Trading Bot for Binance

Một bot giao dịch lưới tự động, tin cậy cho sàn Binance Spot. Bot triển khai chiến lược Grid Trading với module quét thị trường tự động và hệ thống quản lý rủi ro động.

## Tính năng chính

- **Grid Trading**: Chiến lược giao dịch lưới tự động
- **Market Scanner**: Tự động quét và tìm các cặp giao dịch phù hợp
- **Risk Management**: Quản lý rủi ro động với stop-loss và max drawdown
- **Testnet Mode**: Test với Binance Testnet API (không dùng tiền thật, an toàn)
- **State Persistence**: Lưu trạng thái để khôi phục sau khi khởi động lại
- **Comprehensive Logging**: Ghi log chi tiết tất cả các hoạt động

## Yêu cầu

- Python 3.8+
- Binance API Key và Secret Key
- Tài khoản Binance với số dư USDT

## Cài đặt

1. **Clone repository và cài đặt dependencies:**

```bash
cd grid-trading-bot
pip install -r requirements.txt
```

2. **Cấu hình API credentials:**

Tạo file `.env` hoặc set biến môi trường:

```bash
# Windows (PowerShell)
setx BINANCE_API_KEY your_live_api_key
setx BINANCE_API_SECRET your_live_api_secret
setx BINANCE_TESTNET_API_KEY your_testnet_api_key
setx BINANCE_TESTNET_API_SECRET your_testnet_api_secret

# Windows (Command Prompt for current session)
set BINANCE_API_KEY=your_live_api_key
set BINANCE_API_SECRET=your_live_api_secret
set BINANCE_TESTNET_API_KEY=your_testnet_api_key
set BINANCE_TESTNET_API_SECRET=your_testnet_api_secret

# Linux/Mac
export BINANCE_API_KEY=your_live_api_key
export BINANCE_API_SECRET=your_live_api_secret
export BINANCE_TESTNET_API_KEY=your_testnet_api_key
export BINANCE_TESTNET_API_SECRET=your_testnet_api_secret
```

3. **Cấu hình bot:**

Chỉnh sửa file `config.ini` theo nhu cầu của bạn.

## Sử dụng

### Chế độ LIVE (Giao dịch thực)

1. Cấu hình `config.ini`:

   - Set `mode = LIVE`
   - Set `trading_pair = AUTO` (để bot tự tìm cặp) hoặc chỉ định cặp cụ thể (ví dụ: `BTCUSDT`)
   - Cấu hình các thông số rủi ro và grid

2. Chạy bot:

```bash
python main.py
```

### Chế độ TESTNET (Test với Binance Testnet)

1. **Tạo API Key trên Binance Testnet:**

   - Truy cập: https://testnet.binance.vision/
   - Đăng nhập bằng GitHub
   - Tạo API Key và Secret Key
   - Lưu lại API credentials

2. **Cấu hình API keys:**

   - Set biến môi trường với Testnet API keys (không dùng API key Live):

   ```bash
   # Windows (Command Prompt)
   set BINANCE_TESTNET_API_KEY=your_testnet_api_key
   set BINANCE_TESTNET_API_SECRET=your_testnet_api_secret

   # Linux/Mac
   export BINANCE_TESTNET_API_KEY=your_testnet_api_key
   export BINANCE_TESTNET_API_SECRET=your_testnet_api_secret
   ```

3. **Cấu hình `config.ini`:**

   - Set `mode = TESTNET`
   - Set `trading_pair = AUTO` hoặc cặp cụ thể (ví dụ: `BTCUSDT`)
   - Cấu hình các thông số rủi ro và grid
   - Nếu `lower_bound = 0` và `upper_bound = 0`, bot sẽ tự tính từ market data

4. **Chạy testnet:**

```bash
python main.py
```

**Lưu ý:** TESTNET mode sử dụng Binance Testnet API (`https://testnet.binance.vision`) với API key testnet riêng biệt. Nếu bạn gặp lỗi `code=-2015`, hãy kiểm tra lại rằng:
- Đã set biến môi trường `BINANCE_TESTNET_API_KEY` và `BINANCE_TESTNET_API_SECRET`
- Trên trang quản lý API key của Binance Testnet, bật quyền **Enable Spot Trading** cho key đó
- Bạn đang sử dụng đúng cặp giao dịch được hỗ trợ trên testnet

## Cấu hình

### File config.ini

#### [main]

- `mode`: Chế độ hoạt động (`LIVE` hoặc `TESTNET`)
- `trading_pair`: Cặp giao dịch (`AUTO` hoặc cặp cụ thể như `BTCUSDT`)

#### [scanner]

- `min_24h_volume_usdt`: Khối lượng giao dịch 24h tối thiểu (USDT)
- `adx_threshold`: Ngưỡng ADX (ADX thấp = thị trường đi ngang)
- `min_atr_percent`: ATR tối thiểu (%)
- `max_atr_percent`: ATR tối đa (%)
- `candle_timeframe`: Khung thời gian nến (ví dụ: `4h`, `1d`)
- `candle_limit`: Số lượng nến để phân tích

#### [grid]

- `lower_bound`: Giá dưới của lưới (0 nếu dùng AUTO)
- `upper_bound`: Giá trên của lưới (0 nếu dùng AUTO)
- `grid_count`: Số lượng mức lưới

#### [risk_management]

- `total_capital`: Tổng vốn (USDT)
- `risk_per_trade_percent`: Rủi ro cho mỗi lệnh (%)
- `max_drawdown_percent`: Giới hạn thua lỗ tối đa (%)
- `stop_loss_type`: Loại stop-loss (`FIXED` hoặc `DYNAMIC`)
- `stop_loss_value`: Giá trị stop-loss (giá cố định hoặc hệ số ATR)
- `take_profit_on_breakout`: Tự động chốt lời khi giá phá vỡ lên trên (`True`/`False`)

## Quản lý Bot

### Dừng Bot

1. **Tạo file stop signal:**

   ```bash
   touch stop.txt
   ```

2. **Hoặc sử dụng Ctrl+C**

Bot sẽ tự động:

- Hủy tất cả các lệnh đang mở
- Lưu trạng thái cuối cùng
- In báo cáo hiệu suất

### Chạy trên VPS

Sử dụng `screen` hoặc `tmux`:

```bash
# Sử dụng screen
screen -S grid_bot
python main.py
# Nhấn Ctrl+A, sau đó D để detach

# Sử dụng tmux
tmux new -s grid_bot
python main.py
# Nhấn Ctrl+B, sau đó D để detach
```

Hoặc sử dụng `systemd` service (Linux):

Tạo file `/etc/systemd/system/grid-trading-bot.service`:

```ini
[Unit]
Description=Grid Trading Bot
After=network.target

[Service]
Type=simple
User=your_user
WorkingDirectory=/path/to/grid-trading-bot
Environment="BINANCE_API_KEY=your_key"
Environment="BINANCE_API_SECRET=your_secret"
ExecStart=/usr/bin/python3 /path/to/grid-trading-bot/main.py
Restart=always

[Install]
WantedBy=multi-user.target
```

Sau đó:

```bash
sudo systemctl enable grid-trading-bot
sudo systemctl start grid-trading-bot
```

## Logs

Bot ghi log vào file `bot.log`. Logs bao gồm:

- Tất cả các hoạt động giao dịch
- Cảnh báo và lỗi
- Báo cáo hiệu suất

## State File

Bot lưu trạng thái vào file `state.json`:

- Các lệnh đang mở
- Lịch sử giao dịch
- Thống kê PnL

File này được tự động cập nhật và cho phép bot khôi phục trạng thái sau khi khởi động lại.

## Lưu ý quan trọng

1. **Bảo mật**: Không bao giờ commit API keys vào repository. Sử dụng biến môi trường.

2. **Rủi ro**: Giao dịch cryptocurrency có rủi ro. Chỉ sử dụng vốn bạn có thể chấp nhận mất.

3. **Testing**: Luôn test chiến lược trên chế độ TESTNET trước khi chạy LIVE.

4. **Monitoring**: Theo dõi bot thường xuyên, đặc biệt trong thời gian biến động cao.

5. **API Limits**: Bot có cơ chế retry và rate limiting, nhưng vẫn cần cẩn thận với giới hạn API của Binance.

## License

MIT License

## Disclaimer

Bot này được cung cấp "như là" (as-is) và chỉ dùng cho mục đích giáo dục. Tác giả không chịu trách nhiệm cho bất kỳ tổn thất tài chính nào phát sinh từ việc sử dụng bot này.
