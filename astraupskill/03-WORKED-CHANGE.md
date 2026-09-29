# Worked change: prevent one customer editor from overwriting another

The product requirement is concrete: if two administrators open the same customer, saving the older editor must preserve the newer accepted record and keep the older draft available for review. Follow this example through [the UI](../app/static/app.js), [the route](../app/main.py), [the resource service](../app/management.py), and [the ORM model](../app/models.py).

## Reproduce the problem with a disposable customer

![The customer editor used for the disposable record and the hostile-text check](images/02-customer-editor.png)


Create a customer called “Concurrency learner” in Administration. Use a synthetic email address such as `concurrency@example.invalid`. Open the customer in two browser tabs. In the first tab, change the staff note to “Confirmed address by phone” and save. In the second tab, change the company to “Learning Company” and save. The second operation must show a conflict, retain the company draft, and leave the accepted note unchanged in storage.

The request that reads a customer returns its identifier and version together with editable fields. For example:

```json
{
  "id": 12,
  "version": 4,
  "name": "Concurrency learner",
  "email": "concurrency@example.invalid",
  "phone": null,
  "company": null,
  "notes": "Original note"
}
```

These identifiers are illustrative; use the values returned by your own run. The editor stores the reviewed version separately from the field inputs. It must not read a fresh version immediately before every save, because that would erase evidence that the person edited an older record.

## Follow the accepted update

The first PUT sends a complete editable body and a header:

```http
PUT /manage/customers/12
If-Match: 4
Content-Type: application/json

{"name":"Concurrency learner","email":"concurrency@example.invalid",
 "phone":null,"company":null,"notes":"Confirmed address by phone"}
```

Authentication and the administration dependency run before the resource service. `check_expected_version` compares 4 with the current row. Missing headers receive 428, malformed versions receive 422, and a version mismatch receives 409. Passing this check allows validation and assignment, but the ORM still includes its own version condition when writing the row. This second protection matters for code paths with independent sessions or future changes to transaction behavior.

The route commits the transaction and returns the accepted customer. The browser renders that response and clears the draft's dirty marker. It does not display “saved” merely because the submit button was clicked or a request was dispatched.

## Follow the rejected update

![The conflict review the second tab sees after the first tab saved](images/03-conflict-review.png)


The second tab still submits `If-Match: 4`. The database row now has a newer version. The request is rejected before assigning the submitted company or note. The browser's `bindForm` catches the error, reenables the controls, and leaves their values intact.

Click “Review latest while keeping draft.” The latest stored record appears separately from the editable inputs. The old draft still contains the old note as well as the proposed company. Because administration uses full replacement, accepting the new version and immediately saving could replace that newer note. Read the comparison and update your draft to combine the intended company change with the accepted note. Only then acknowledge the reviewed version and save.

This is deliberately a human review step. Automatically merging arbitrary text or always preferring the current tab would hide a product decision. A future exercise can offer field-level merge assistance, but it needs explicit rules and tests.

## Verify the change

Run the focused example in [test_crud_and_files.py](../tests/test_crud_and_files.py). It creates a customer, performs an accepted edit, attempts a stale edit, and verifies the stored result. The browser verifier additionally demonstrates retained input and the review interaction. Both layers matter: a correct API can still have a frontend that clears the user's work after 409.

Now vary the example. Submit an unknown field, a duplicate customer email, an inactive assignee on a ticket, or a delete request for a referenced customer. Predict the status and unchanged state before running it. Your review notes should describe which boundary rejects each case and why no partial update is committed.
