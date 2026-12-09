-- Schema SQLite cho SnackShop (sinh tự động bằng scripts/export_schema.py)
-- Mở bằng DB Browser for SQLite hoặc chạy:  sqlite3 snack_shop.db < database/snack_shop_sqlite.sql


CREATE TABLE categories (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	slug VARCHAR(120) NOT NULL, 
	icon VARCHAR(10), 
	PRIMARY KEY (id), 
	UNIQUE (name), 
	UNIQUE (slug)
);

CREATE TABLE cau_hinh_he_thong (
	"key" VARCHAR(60) NOT NULL, 
	value TEXT NOT NULL, 
	PRIMARY KEY ("key")
);

CREATE TABLE chi_nhanh (
	id INTEGER NOT NULL, 
	code VARCHAR(10) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	address VARCHAR(255), 
	phone VARCHAR(20), 
	is_active BOOLEAN NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);

CREATE TABLE suppliers (
	id INTEGER NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	contact_name VARCHAR(120), 
	phone VARCHAR(20), 
	email VARCHAR(120), 
	address VARCHAR(255), 
	note VARCHAR(500), 
	created_at DATETIME, 
	PRIMARY KEY (id)
);

CREATE TABLE products (
	id INTEGER NOT NULL, 
	name VARCHAR(180) NOT NULL, 
	slug VARCHAR(200) NOT NULL, 
	description TEXT, 
	price INTEGER NOT NULL, 
	sale_price INTEGER, 
	cost_price INTEGER, 
	image_filename VARCHAR(255), 
	image_source VARCHAR(10), 
	category_id INTEGER NOT NULL, 
	supplier_id INTEGER, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (slug), 
	FOREIGN KEY(category_id) REFERENCES categories (id), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id)
);

CREATE TABLE users (
	id INTEGER NOT NULL, 
	full_name VARCHAR(120) NOT NULL, 
	email VARCHAR(120) NOT NULL, 
	phone VARCHAR(20), 
	address VARCHAR(255), 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	is_locked BOOLEAN NOT NULL, 
	last_login_at DATETIME, 
	branch_id INTEGER, 
	totp_secret VARCHAR(64), 
	totp_enabled BOOLEAN NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(branch_id) REFERENCES chi_nhanh (id)
);

CREATE INDEX ix_users_branch_id ON users (branch_id);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE INDEX ix_users_role ON users (role);

CREATE TABLE vouchers (
	id INTEGER NOT NULL, 
	code VARCHAR(30) NOT NULL, 
	description VARCHAR(255), 
	discount_type VARCHAR(10) NOT NULL, 
	discount_value INTEGER NOT NULL, 
	max_discount_amount INTEGER, 
	min_order_amount INTEGER NOT NULL, 
	usage_limit INTEGER, 
	used_count INTEGER NOT NULL, 
	expires_at DATETIME, 
	active BOOLEAN NOT NULL, 
	branch_id INTEGER, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(branch_id) REFERENCES chi_nhanh (id)
);

CREATE INDEX ix_vouchers_branch_id ON vouchers (branch_id);

CREATE TABLE cart_items (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_product UNIQUE (user_id, product_id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE TABLE chuyen_kho (
	id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	product_id INTEGER NOT NULL, 
	from_branch_id INTEGER NOT NULL, 
	to_branch_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	note VARCHAR(255), 
	created_by_id INTEGER, 
	created_at DATETIME, 
	status VARCHAR(20) NOT NULL, 
	handled_by_id INTEGER, 
	handled_at DATETIME, 
	response_note VARCHAR(255), 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(from_branch_id) REFERENCES chi_nhanh (id), 
	FOREIGN KEY(to_branch_id) REFERENCES chi_nhanh (id), 
	FOREIGN KEY(created_by_id) REFERENCES users (id), 
	FOREIGN KEY(handled_by_id) REFERENCES users (id)
);

CREATE INDEX ix_chuyen_kho_created_at ON chuyen_kho (created_at);

CREATE INDEX ix_chuyen_kho_from_branch_id ON chuyen_kho (from_branch_id);

CREATE INDEX ix_chuyen_kho_product_id ON chuyen_kho (product_id);

CREATE INDEX ix_chuyen_kho_status ON chuyen_kho (status);

CREATE INDEX ix_chuyen_kho_to_branch_id ON chuyen_kho (to_branch_id);

CREATE TABLE nhat_ky_he_thong (
	id INTEGER NOT NULL, 
	user_id INTEGER, 
	user_email VARCHAR(120), 
	user_role VARCHAR(20), 
	category VARCHAR(20) NOT NULL, 
	action VARCHAR(60) NOT NULL, 
	level VARCHAR(10) NOT NULL, 
	description VARCHAR(500) NOT NULL, 
	ip_address VARCHAR(45), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_nhat_ky_he_thong_category ON nhat_ky_he_thong (category);

CREATE INDEX ix_nhat_ky_he_thong_created_at ON nhat_ky_he_thong (created_at);

CREATE INDEX ix_nhat_ky_he_thong_level ON nhat_ky_he_thong (level);

CREATE INDEX ix_nhat_ky_he_thong_user_id ON nhat_ky_he_thong (user_id);

CREATE TABLE orders (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	receiver_name VARCHAR(120) NOT NULL, 
	receiver_phone VARCHAR(20) NOT NULL, 
	shipping_address VARCHAR(255) NOT NULL, 
	note VARCHAR(255), 
	subtotal_amount INTEGER NOT NULL, 
	discount_amount INTEGER NOT NULL, 
	voucher_codes VARCHAR(255), 
	total_amount INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	payment_method VARCHAR(20), 
	bank_code VARCHAR(20), 
	is_paid BOOLEAN NOT NULL, 
	payos_order_code BIGINT, 
	payos_checkout_url VARCHAR(500), 
	refund_status VARCHAR(10), 
	refund_amount INTEGER, 
	refund_requested_at DATETIME, 
	refund_note VARCHAR(255), 
	refund_at DATETIME, 
	refund_by_id INTEGER, 
	channel VARCHAR(20) NOT NULL, 
	branch_id INTEGER, 
	handled_by_id INTEGER, 
	handled_at DATETIME, 
	completed_at DATETIME, 
	request_type VARCHAR(20), 
	request_reason VARCHAR(255), 
	request_status VARCHAR(20), 
	request_at DATETIME, 
	request_note VARCHAR(255), 
	request_handled_by_id INTEGER, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (code), 
	UNIQUE (payos_order_code), 
	FOREIGN KEY(refund_by_id) REFERENCES users (id), 
	FOREIGN KEY(branch_id) REFERENCES chi_nhanh (id), 
	FOREIGN KEY(handled_by_id) REFERENCES users (id), 
	FOREIGN KEY(request_handled_by_id) REFERENCES users (id)
);

CREATE INDEX ix_orders_branch_id ON orders (branch_id);

CREATE INDEX ix_orders_created_at ON orders (created_at);

CREATE INDEX ix_orders_refund_status ON orders (refund_status);

CREATE INDEX ix_orders_status ON orders (status);

CREATE TABLE phieu_dieu_chinh (
	id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	branch_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	system_qty INTEGER NOT NULL, 
	actual_qty INTEGER NOT NULL, 
	diff INTEGER NOT NULL, 
	reason VARCHAR(20) NOT NULL, 
	note VARCHAR(255), 
	status VARCHAR(20) NOT NULL, 
	created_by_id INTEGER NOT NULL, 
	created_at DATETIME, 
	reviewed_by_id INTEGER, 
	reviewed_at DATETIME, 
	review_note VARCHAR(255), 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(branch_id) REFERENCES chi_nhanh (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(created_by_id) REFERENCES users (id), 
	FOREIGN KEY(reviewed_by_id) REFERENCES users (id)
);

CREATE INDEX ix_phieu_dieu_chinh_branch_id ON phieu_dieu_chinh (branch_id);

CREATE INDEX ix_phieu_dieu_chinh_created_at ON phieu_dieu_chinh (created_at);

CREATE INDEX ix_phieu_dieu_chinh_product_id ON phieu_dieu_chinh (product_id);

CREATE INDEX ix_phieu_dieu_chinh_status ON phieu_dieu_chinh (status);

CREATE TABLE phieu_nhap (
	id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	created_by_id INTEGER NOT NULL, 
	assigned_to_id INTEGER, 
	received_by_id INTEGER, 
	branch_id INTEGER, 
	status VARCHAR(20) NOT NULL, 
	note VARCHAR(500), 
	total_amount INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	transfer_id INTEGER, 
	created_at DATETIME, 
	received_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	FOREIGN KEY(created_by_id) REFERENCES users (id), 
	FOREIGN KEY(assigned_to_id) REFERENCES users (id), 
	FOREIGN KEY(received_by_id) REFERENCES users (id), 
	FOREIGN KEY(branch_id) REFERENCES chi_nhanh (id)
);

CREATE INDEX ix_phieu_nhap_branch_id ON phieu_nhap (branch_id);

CREATE TABLE reviews (
	id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	rating INTEGER NOT NULL, 
	comment TEXT, 
	created_at DATETIME, 
	reply_text TEXT, 
	reply_at DATETIME, 
	reply_by_id INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_product_user_review UNIQUE (product_id, user_id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(reply_by_id) REFERENCES users (id)
);

CREATE TABLE saved_vouchers (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	voucher_id INTEGER NOT NULL, 
	saved_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_voucher UNIQUE (user_id, voucher_id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(voucher_id) REFERENCES vouchers (id)
);

CREATE TABLE ton_kho (
	id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	branch_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_ton_kho_product_branch UNIQUE (product_id, branch_id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(branch_id) REFERENCES chi_nhanh (id)
);

CREATE INDEX ix_ton_kho_branch_id ON ton_kho (branch_id);

CREATE INDEX ix_ton_kho_product_id ON ton_kho (product_id);

CREATE TABLE wishlists (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_product_wishlist UNIQUE (user_id, product_id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE TABLE chi_tiet_chuyen_kho (
	id INTEGER NOT NULL, 
	transfer_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(transfer_id) REFERENCES chuyen_kho (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_chi_tiet_chuyen_kho_transfer_id ON chi_tiet_chuyen_kho (transfer_id);

CREATE TABLE chi_tiet_phieu_nhap (
	id INTEGER NOT NULL, 
	receipt_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	received_quantity INTEGER, 
	import_price INTEGER NOT NULL, 
	expiry_date DATE, 
	remaining_quantity INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(receipt_id) REFERENCES phieu_nhap (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE TABLE order_items (
	id INTEGER NOT NULL, 
	order_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	product_name VARCHAR(180) NOT NULL, 
	price INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	cost_price INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES orders (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE TABLE order_status_logs (
	id INTEGER NOT NULL, 
	order_id INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	actor_id INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES orders (id), 
	FOREIGN KEY(actor_id) REFERENCES users (id)
);

CREATE INDEX ix_order_status_logs_order_id ON order_status_logs (order_id);

CREATE TABLE order_vouchers (
	id INTEGER NOT NULL, 
	order_id INTEGER NOT NULL, 
	voucher_code VARCHAR(30) NOT NULL, 
	discount_amount INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES orders (id)
);

CREATE TABLE review_media (
	id INTEGER NOT NULL, 
	review_id INTEGER NOT NULL, 
	kind VARCHAR(10) NOT NULL, 
	filename VARCHAR(120) NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(review_id) REFERENCES reviews (id)
);

CREATE INDEX ix_review_media_review_id ON review_media (review_id);

CREATE TABLE shipments (
	id INTEGER NOT NULL, 
	order_id INTEGER NOT NULL, 
	tracking_code VARCHAR(40) NOT NULL, 
	carrier VARCHAR(60) NOT NULL, 
	driver_name VARCHAR(120), 
	driver_phone VARCHAR(20), 
	status VARCHAR(20) NOT NULL, 
	driver_rating INTEGER, 
	driver_rating_comment VARCHAR(255), 
	rated_at DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (order_id), 
	FOREIGN KEY(order_id) REFERENCES orders (id), 
	UNIQUE (tracking_code)
);

CREATE INDEX ix_shipments_status ON shipments (status);

CREATE TABLE lo_xuat (
	id INTEGER NOT NULL, 
	ref_type VARCHAR(20) NOT NULL, 
	ref_id INTEGER NOT NULL, 
	lot_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	supplier_id INTEGER, 
	import_price INTEGER NOT NULL, 
	expiry_date DATE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(lot_id) REFERENCES chi_tiet_phieu_nhap (id)
);

CREATE INDEX ix_lo_xuat_ref ON lo_xuat (ref_type, ref_id);

CREATE TABLE phieu_tra_ncc (
	id INTEGER NOT NULL, 
	code VARCHAR(30) NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	branch_id INTEGER, 
	product_id INTEGER NOT NULL, 
	lot_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_price INTEGER NOT NULL, 
	amount INTEGER NOT NULL, 
	reason VARCHAR(255), 
	created_by_id INTEGER, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	FOREIGN KEY(branch_id) REFERENCES chi_nhanh (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	UNIQUE (lot_id), 
	FOREIGN KEY(lot_id) REFERENCES chi_tiet_phieu_nhap (id), 
	FOREIGN KEY(created_by_id) REFERENCES users (id)
);

CREATE INDEX ix_phieu_tra_ncc_branch_id ON phieu_tra_ncc (branch_id);

CREATE TABLE shipment_events (
	id INTEGER NOT NULL, 
	shipment_id INTEGER NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	note VARCHAR(255), 
	actor_id INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(shipment_id) REFERENCES shipments (id), 
	FOREIGN KEY(actor_id) REFERENCES users (id)
);

CREATE INDEX ix_shipment_events_shipment_id ON shipment_events (shipment_id);
