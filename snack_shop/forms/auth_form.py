import re

from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Regexp, Optional, ValidationError
from utils.password_policy import strong_password, POLICY_TEXT

# Số điện thoại di động VN: bắt đầu bằng 0, đầu số hợp lệ 03/05/07/08/09, tổng 10 chữ số
VN_PHONE_REGEX = r"^0(3[2-9]|5[2-9]|7[0-9]|8[1-9]|9[0-9])[0-9]{7}$"
VN_PHONE_MESSAGE = "Số điện thoại không đúng định dạng VN (vd: 0912345678)."


# Đăng ký: số điện thoại phải đúng 10 chữ số (không hơn, không thiếu)
PHONE_10_REGEX = r"^\d{10}$"
PHONE_10_MESSAGE = "Số điện thoại phải gồm đúng 10 chữ số."


def _strip(value):
    return value.strip() if isinstance(value, str) else value


def _strip_lower(value):
    return value.strip().lower() if isinstance(value, str) else value


def email_has_at(form, field):
    """Email bắt buộc có đúng một ký tự @ với phần trước và phần sau không rỗng."""
    value = field.data or ""
    local, sep, domain = value.partition("@")
    if not sep or not local or not domain or "@" in domain:
        raise ValidationError("Email phải có ký tự @ (vd: tenban@gmail.com).")


GMAIL_LOCAL_REGEX = re.compile(r"^[a-z0-9]{6,30}$")
GMAIL_MESSAGE = "Vui lòng dùng địa chỉ Gmail (ví dụ: tenban@gmail.com)."


def gmail_only(form, field):
    """Đăng ký tài khoản khách hàng chỉ nhận địa chỉ có đuôi đúng @gmail.com."""
    local, _, domain = (field.data or "").partition("@")
    if domain != "gmail.com":
        raise ValidationError(GMAIL_MESSAGE)
    if not GMAIL_LOCAL_REGEX.match(local):
        raise ValidationError("Tên Gmail gồm 6–30 ký tự chữ và số, không có dấu chấm hay ký tự đặc biệt (vd: tenban@gmail.com).")


class LoginForm(FlaskForm):
    # Cho phép nhập đầy đủ email hoặc chỉ tên đăng nhập (vd: quanlychuoi)
    email = StringField("Email hoặc tên đăng nhập", validators=[DataRequired(message="Vui lòng nhập email hoặc tên đăng nhập."), Length(max=120)])
    password = PasswordField("Mật khẩu", validators=[DataRequired(message="Vui lòng nhập mật khẩu.")])
    submit = SubmitField("Đăng nhập")


class RegisterForm(FlaskForm):
    full_name = StringField("Họ và tên", validators=[DataRequired(), Length(min=2, max=120)])
    email = StringField("Email (Gmail)", filters=[_strip_lower], validators=[
        DataRequired(message="Vui lòng nhập email."), email_has_at, gmail_only, Email(message="Email không hợp lệ."), Length(max=120)])
    phone = StringField("Số điện thoại", filters=[_strip], validators=[
        DataRequired(message="Vui lòng nhập số điện thoại."), Regexp(PHONE_10_REGEX, message=PHONE_10_MESSAGE)])
    password = PasswordField("Mật khẩu", validators=[DataRequired(), strong_password], description=POLICY_TEXT)
    confirm_password = PasswordField(
        "Xác nhận mật khẩu",
        validators=[DataRequired(), EqualTo("password", message="Mật khẩu xác nhận không khớp")],
    )
    submit = SubmitField("Đăng ký")


class ProfileForm(FlaskForm):
    full_name = StringField("Họ và tên", validators=[DataRequired(), Length(min=2, max=120)])
    phone = StringField("Số điện thoại", validators=[Optional(), Regexp(VN_PHONE_REGEX, message=VN_PHONE_MESSAGE)])
    address = StringField("Địa chỉ nhận hàng mặc định", validators=[Optional(), Length(max=255)])
    submit = SubmitField("Lưu thông tin")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField("Mật khẩu hiện tại", validators=[DataRequired()])
    new_password = PasswordField("Mật khẩu mới", validators=[DataRequired(), strong_password], description=POLICY_TEXT)
    confirm_password = PasswordField(
        "Xác nhận mật khẩu mới",
        validators=[DataRequired(), EqualTo("new_password", message="Mật khẩu xác nhận không khớp")],
    )
    submit = SubmitField("Đổi mật khẩu")
