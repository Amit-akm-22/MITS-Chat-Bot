CREATE DATABASE IF NOT EXISTS mits_chatbot;
CREATE USER IF NOT EXISTS 'mits'@'localhost' IDENTIFIED BY 'mits_password';
GRANT ALL PRIVILEGES ON mits_chatbot.* TO 'mits'@'localhost';
FLUSH PRIVILEGES;
