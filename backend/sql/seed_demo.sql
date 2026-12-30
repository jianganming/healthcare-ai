-- 演示账号初始化脚本
-- 只使用 INSERT IGNORE，不覆盖已有账号。
-- admin/admin 仅用于新练习库；已有库请使用现有密码，本脚本不会重置密码。

USE medical_assistant;

INSERT IGNORE INTO users (user_id, username, password, role, name)
SELECT '1', 'admin', 'admin', 'admin', '系统管理员'
WHERE NOT EXISTS (SELECT 1 FROM users WHERE username = 'admin');

INSERT IGNORE INTO users (user_id, username, password, role, name)
SELECT '2', 'doctor', 'doctor', 'doctor', '值班医生'
WHERE NOT EXISTS (SELECT 1 FROM users WHERE username = 'doctor');

INSERT IGNORE INTO staff
  (id, name, gender, department, type, title, level, role, patients_seen, extra)
VALUES
  (1, '王医生', '男', '全科医学科', '医生', '主治医师', '中级', '医生', 0, ''),
  (2, '李护士', '女', '护理部', '护士', '主管护师', '中级', '护士', 0, '');
