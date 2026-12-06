-- v19: the water reminder can also be spoken by the house's Alexa (Voice Monkey).
ALTER TABLE water_settings ADD COLUMN alexa INTEGER NOT NULL DEFAULT 0 CHECK (alexa IN (0, 1));
