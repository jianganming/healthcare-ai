-- 仁心医院智慧医疗平台 MySQL 表结构
-- 说明：
-- 1. 本脚本用于新环境初始化，所有 CREATE TABLE 都使用 IF NOT EXISTS。
-- 2. 应用不会自动 DROP TABLE，也不会覆盖已有业务数据。
-- 3. 已有 medical_assistant 数据库可直接对照本脚本检查字段。
-- 4. IF NOT EXISTS 不会升级旧表。已有库运行 scripts/migrate_legacy_schema.py 查看兼容迁移计划。
-- 5. users 使用字符串编号；整数历史编号由应用兼容，其他业务主键使用 AUTO_INCREMENT。

CREATE DATABASE IF NOT EXISTS medical_assistant
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE medical_assistant;

-- 患者主档
CREATE TABLE IF NOT EXISTS patients (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(50) NOT NULL,
  gender VARCHAR(10) DEFAULT '未说明',
  age INT DEFAULT 0,
  department VARCHAR(50) DEFAULT '待分诊',
  phone VARCHAR(30) DEFAULT NULL,
  id_card VARCHAR(30) DEFAULT NULL,
  status VARCHAR(20) DEFAULT '待就诊',
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_patients_name (name),
  INDEX idx_patients_department (department),
  INDEX idx_patients_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 医护人员
CREATE TABLE IF NOT EXISTS staff (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(50) NOT NULL,
  gender VARCHAR(10) DEFAULT '未说明',
  department VARCHAR(50) DEFAULT '全科',
  type VARCHAR(20) DEFAULT '医生',
  title VARCHAR(50) DEFAULT '医师',
  level VARCHAR(50) DEFAULT '初级',
  role VARCHAR(50) DEFAULT '医生',
  patients_seen INT DEFAULT 0,
  extra TEXT,
  INDEX idx_staff_department (department),
  INDEX idx_staff_role (role)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 系统登录用户
CREATE TABLE IF NOT EXISTS users (
  user_id VARCHAR(50) PRIMARY KEY,
  username VARCHAR(50) NOT NULL UNIQUE,
  password VARCHAR(200) NOT NULL,
  role VARCHAR(30) DEFAULT 'user',
  name VARCHAR(50) DEFAULT '',
  INDEX idx_users_role (role)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 门诊挂号和候诊队列
CREATE TABLE IF NOT EXISTS registrations (
  reg_id INT AUTO_INCREMENT PRIMARY KEY,
  patient_id INT NOT NULL,
  patient_name VARCHAR(50) NOT NULL,
  department VARCHAR(50) NOT NULL,
  symptoms VARCHAR(500) DEFAULT '',
  priority VARCHAR(20) DEFAULT '普通',
  status VARCHAR(20) DEFAULT '待叫号',
  queue_number INT NOT NULL,
  reg_date DATE NOT NULL,
  doctor_id INT DEFAULT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_reg_patient (patient_id),
  INDEX idx_reg_queue (department, reg_date, status, queue_number),
  INDEX idx_reg_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 结构化病历
CREATE TABLE IF NOT EXISTS medical_records (
  record_id INT AUTO_INCREMENT PRIMARY KEY,
  patient_id INT NOT NULL,
  patient_name VARCHAR(50) NOT NULL,
  diagnosis TEXT,
  medications TEXT,
  examinations TEXT,
  treatment TEXT,
  doctor VARCHAR(50) DEFAULT '',
  visit_date DATE NOT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_medical_records_patient (patient_id),
  INDEX idx_medical_records_date (visit_date),
  INDEX idx_med_records_doctor (doctor)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 历史课件兼容病历表。
-- 新代码主要使用 medical_records，保留该表是为了兼容原项目数据。
CREATE TABLE IF NOT EXISTS records (
  record_id INT AUTO_INCREMENT PRIMARY KEY,
  patient_id INT NOT NULL,
  doctor_id INT DEFAULT NULL,
  diagnosis VARCHAR(255) DEFAULT '',
  content TEXT,
  record_date DATE NOT NULL,
  INDEX idx_records_patient (patient_id),
  INDEX idx_records_date (record_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 医嘱
CREATE TABLE IF NOT EXISTS orders (
  order_id INT AUTO_INCREMENT PRIMARY KEY,
  patient_id INT NOT NULL,
  patient_name VARCHAR(50) NOT NULL,
  order_type VARCHAR(20) DEFAULT '用药',
  content TEXT NOT NULL,
  doctor VARCHAR(50) DEFAULT '',
  status VARCHAR(20) DEFAULT '待审核',
  extra TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_orders_patient (patient_id),
  INDEX idx_orders_status (status),
  INDEX idx_orders_doctor (doctor)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 病区和床位。beds_json 保存床位数组，便于与历史课件兼容。
CREATE TABLE IF NOT EXISTS wards (
  ward_id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(50) NOT NULL,
  department VARCHAR(50) NOT NULL,
  capacity INT DEFAULT 4,
  beds_json JSON,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_wards_department (department)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
