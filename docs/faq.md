# FAQ

???+ question "Why does a reading appear on a card but not in the chart?"

    A CBS summary card may contain a reading without a donation date. Donor Dashboard stores it as a snapshot. Charts use dated donations. If you know the date, enter a dated record with **Add donation**.

??? question "Can each donor use the same paired Firefox profile?"

    The container profile pairs with one Donor Dashboard user and stays signed in to one CBS account. Other donors can use separate personal Firefox profiles and capture tokens, enter data manually, or use the Chromium connection when enabled.

??? question "Why can I see two appointments after CBS reschedules one?"

    Some CBS pages omit appointment identifiers. In that case, the importer matches by start time, type, and location. A new time can produce another record until CBS reports a cancellation or explicitly says there are no upcoming appointments.

??? question "Does closing the Firefox viewer stop imports?"

    Closing the viewer leaves the container browser running. Keep its CBS dashboard tab open. Closing Firefox itself, stopping the container, or losing the CBS session pauses capture.

??? question "Does Disconnect delete my donation records?"

    **Disconnect** clears the Chromium session and cancels pending or running jobs. Previously imported records still appear. The separate paired Firefox capture is authorized through its own token under **API**.
