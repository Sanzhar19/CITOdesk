IF COL_LENGTH(N'dbo.doctors',N'consultation_fee') IS NULL
 ALTER TABLE dbo.doctors ADD consultation_fee DECIMAL(12,2) NOT NULL DEFAULT 5000 CHECK(consultation_fee>=0);
GO
