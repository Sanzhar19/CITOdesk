-- Экспертная оценка. Повторный запуск сохраняет существующие данные.
IF OBJECT_ID(N'dbo.expert_sessions',N'U') IS NULL
BEGIN
 CREATE TABLE dbo.expert_sessions (
  id INT IDENTITY PRIMARY KEY, user_id INT NOT NULL REFERENCES dbo.users(id),
  recommendation NVARCHAR(500) NOT NULL, explanation NVARCHAR(4000) NOT NULL,
  created_at DATETIME2(0) NOT NULL DEFAULT GETDATE()
 );
 CREATE TABLE dbo.expert_criteria (
  session_id INT NOT NULL REFERENCES dbo.expert_sessions(id),
  criterion NVARCHAR(120) NOT NULL, weight INT NOT NULL CHECK(weight BETWEEN 0 AND 100),
  PRIMARY KEY(session_id,criterion)
 );
 CREATE TABLE dbo.expert_scores (
  session_id INT NOT NULL REFERENCES dbo.expert_sessions(id),
  expert NVARCHAR(120) NOT NULL, alternative NVARCHAR(120) NOT NULL,
  criterion NVARCHAR(120) NOT NULL, score INT NOT NULL CHECK(score BETWEEN 1 AND 10),
  PRIMARY KEY(session_id,expert,alternative,criterion)
 );
 CREATE TABLE dbo.expert_results (
  session_id INT NOT NULL REFERENCES dbo.expert_sessions(id),
  alternative NVARCHAR(120) NOT NULL, place INT NOT NULL, total DECIMAL(6,4) NOT NULL,
  PRIMARY KEY(session_id,alternative)
 );
END;
GO
