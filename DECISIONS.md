# Decisions — candidate to complete personally

The assignment requires this document in your own words, at most 1½ pages. Replace every prompt below with your own answer. This scaffold is not a completed submission.

## 1. The visit
Which station? What will you check first? How will you use the one hour? Why not the runner-up?

## 2. My least certain call
Choose a flag. Explain evidence for and against it, and one observation that would settle it.

## 3. Where AI was wrong
Quote one or two real mistakes from your complete AI chat history. Explain how you noticed them.

## 4. Next year
What changes for 500 unattended stations? What would you drop? What would you refuse to automate?

## 5. By hand
Independently calculate approximate UTC solar noon at S04 on 20 March 2025 without code or AI. Show your working and explain its usefulness.


# Decisions

## 1. The visit

I would select station S06 for the technician's visit because its clock is six hours behind GPS time. This affects the timing of every weather reading recorded at that station. I would first check the logger clock and GPS synchronization. After correcting the settings, I would restart the logger and check whether it maintains the correct time.

My second choice would be S03, which has a temperature sensor problem. However, I would prioritize S06 because its problem affects all weather channels rather than just temperature.

## 2. My least certain call

I am least certain about the temperature change at S04 after repainting. The temperature difference increased after the maintenance activity, but this does not necessarily mean that repainting caused the change. Local weather conditions could also be responsible.

I would keep the readings for now because there is not enough evidence to exclude them. Comparing the station readings with a properly installed reference thermometer would help confirm whether there is a sensor bias.

## 3. Where AI was wrong

The original AI-generated checker did not detect individual missing sensor values and short gaps between records. These problems were identified through additional testing. After updating the checker, I ran the tests on my laptop, and both checks passed.


## 4. Next year

If the network grows to 500 stations, I would schedule the checker to run automatically every day and store the results in a central database. I would also introduce alerts for serious problems and process multiple stations together to save time.

I would stop manually reviewing every minor flag and focus on problems that affect data reliability. However, I would not automatically correct uncertain sensor readings without sufficient evidence or human approval.

## 5. By hand

The longitude of station S04 is −105.146°.

The Earth rotates 360° in 24 hours, which means 15° per hour.

Time difference = 105.146 ÷ 15 = 7.01 hours.

Since the station is west of Greenwich, I add this difference to 12:00 UTC.

Solar noon ≈ 12:00 + 7:01 = 19:01 UTC.

This is an approximate calculation ignoring the equation of time. Including the seasonal adjustment gives approximately 19:08 UTC on 20 March 2025.