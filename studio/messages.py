"""User-facing messages for database recovery and production availability."""


class DatabaseMessages:
    PUBLICATION_BACKUP_INVALID = (
        "Bản sao lưu trước migration không hợp lệ. Hãy giữ file và kiểm tra trước khi nâng cấp."
    )
    PUBLICATION_MIGRATION_MISMATCH = "Không thể bảo toàn lịch đăng cũ."
    LEGACY_DESTINATION_EXISTS = "Chọn file mới; không ghi đè database hoặc bản sao lưu hiện có."
    LEGACY_SOURCE_MISSING = "Không tìm thấy database nguồn."
    LEGACY_SCHEMA_INCONSISTENT = (
        "Schema lịch đăng không đồng nhất; không tự đoán dữ liệu cần khôi phục."
    )
    LEGACY_UNMAPPED_PUBLICATIONS = (
        "Có lịch đăng ngoài ánh xạ tương thích; giữ database nguồn để kiểm tra."
    )
    LEGACY_PUBLICATIONS_MISMATCH = "Không bảo toàn được lịch đăng trong bản tương thích."
    LEGACY_PUBLICATIONS_MISSING = "Database không có đầy đủ lịch đăng để xuất tương thích."
    LEGACY_INTEGRITY_FAILED = "Bản tương thích không vượt qua kiểm tra SQLite."


class ProductionMessages:
    BATCH_WAITING = "Đang chờ · thử lại sau {seconds}s · {reason}"
    BATCH_WAIT_DEFAULT = "Dịch vụ chưa sẵn sàng; giữ các MP4 đã hoàn tất."
    BATCH_BLOCKED = "Đã dừng · {reason} · Kiểm tra kết nối/key rồi bấm Tiếp tục"
    BATCH_RETRY_SUMMARY = "Đã xong {done}/{total} MP4 · cần thử lại · {reason}"
    BATCH_RETRY_DEFAULT = "Xem chi tiết từng video trước khi tiếp tục."
