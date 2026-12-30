# CEDAR 1.0.3

## tasks.mine

Open My tasks to see your assignments in this workspace.

## tasks.claim

Check available work in My tasks. Verify the project and step before claiming.

## tasks.resume

Choose an in-progress item in My tasks and check its step. Opening a reservation requires your action.

## projects.home

Find the project by name in Projects. For assigned annotation work, use My tasks.

## projects.create

Start a project in Projects. Enter its name. Assign participants when creating a batch.

## projects.batch

Select a project and review its batches and tasks.

## projects.progress

Select a project and check completion by batch and step.

## templates.home

Open Templates, select a template and verify its version.

## templates.create

Create a workspace template in Templates. Configure its fields and save the draft.

## templates.publish

Review the fields and preview of a workspace draft, then choose Publish for that version.

## datasets.home

Open Datasets and browse a folder you can access to find a dataset by name.

## datasets.create

Select a writable folder and create a dataset. Check its purpose and template.

## datasets.freeze

Check the draft and review status in Version Lineage. Publish a version once eligible.

## datasets.versions

Open Version Lineage for a dataset and choose a frozen version by number.

## datasets.draft

Check edit access before opening the dataset draft. Frozen versions retain their contents.

## datasets.lineage

Open Version Lineage on a dataset. Select a version to inspect its sources.

## exports.home

Use the chat export card or open Exports in the dataset folder to check progress or download a completed file. To start a new export, select a frozen version in Dataset Version Management, click Export next to the version, choose the format and attachments, then click Generate Export.

## exports.create

In Dataset Version Management, select a frozen version or publish a train or test version first if you only have a draft. Click Export next to the version number, choose JSONL, CSV or CEDAR Exchange v1 and optionally include attachments. You can also select the version and options in the chat card and confirm to export and download the ZIP.

## exports.download

In the chat export card, select a dataset and frozen version. Download a ready ZIP, or choose the format and attachments and confirm a new export. The download starts when the ZIP is ready.

## runners.home

Open Runners to inspect pipeline definitions and published versions.

## runners.create

Create a definition in Runners and configure inputs, outputs and images for each stage.

## runners.model

In Evaluation runners, open Model registry and register a model. Add the reproducible version separately.

## runners.publish

Select a runner. Review the pipeline and version configuration before publishing.

## evaluations.home

Open Evaluations and check the model and status in the run list.

## evaluations.create

Prepare a frozen test set, a model and a published runner. Start a task in Evaluations and verify the versions before submitting.

## evaluations.report

Use the chat download form to select an evaluation and attempt, then download a Markdown or JSON report, available metrics or predictions. If scores are missing, inspect the pipeline for predictions and a report.

## evaluations.pipeline

Check the attempt, node status and alerts in the evaluation pipeline.

## evaluations.compare

Open Compare in Evaluations, select two compatible runs and inspect metric differences.

## jobs.timeline

Open the async timeline to review job progress and events.

## jobs.failed

Find the failed job in the timeline and inspect recent events. Opening the timeline does not retry it.

## acl.members

Creating a member requires a platform account first, then workspace membership. If the person has no account, a platform admin opens Platform Admin / Users / New User, enters the username and initial password in the Web form only, and clicks Create User. Never share a password in chat. Once the account exists, a workspace admin opens Access / Add Member, selects the platform user or enters their user ID if no list is available, leaves Workspace Admin off for a regular member, and confirms Add Member. Select the member to review module grants separately.

## acl.modules

Select a member in access management and review module grants. Check folder access separately.

## projects.edit

Select a project and compare its name and description before saving changes.

## projects.newbatch

Choose a project, a published template version and a batch name. Assign people or groups to each step before importing samples.

## runners.edit

Choose a runner and verify the name and description changes. Editing metadata does not publish a version.

## tasks.submit

Submit your latest saved annotation after checking the lease and draft version.

## tasks.review

Approve or return a review or acceptance task after checking the submitted revision.

## evaluations.trigger

Start the selected queued evaluation attempt in the local simulator.

## evaluations.rerun

Queue a new attempt for a finished evaluation without replacing earlier attempts.

## evaluations.cancel

Request cancellation of the current active evaluation attempt.

## evaluations.retry

Select a failed node from the latest attempt for a simulated retry.

## projects.configure

Open Step assignments and configure each step with at least one active participant. Groups are optional.

## projects.step

Use Step assignments to change participants. People who lose eligibility release claims but keep drafts. Use Edit project for claim settings.

## projects.samples

Import batch samples. Verify the template, steps and scope in Project batches.

## projects.preannotations

Import mapped preannotations. Verify the template, steps and scope in Project batches.

## projects.dialogues

Import dialogue package. Verify the template, steps and scope in Project batches.

## projects.assign

Assign task. Select an available attempt and check the assignee in Project details.

## projects.cancel

Cancel work item. Verify the work item and cancellation reason in Project details. Cancellation cannot be undone in chat.

## projects.export

In the chat export card, select the project, batch and status. Download a completed ZIP or choose JSONL or CSV and optional attachments, then confirm to export and download.

## projects.migrate

Migrate project data. Review filters and the destination in Project exports.

## tasks.open

Open reserved task. Check your reservation in My tasks. Opening it starts the edit lease.

## tasks.release

Release remaining reservations. Releases your reservations and active edit leases for this step. Saved drafts remain.

## tasks.save

Save annotation draft. Check the current lease and draft version in My tasks.

## tasks.skip

Skip active task. Check the current lease and draft version in My tasks.

## templates.derive

Create template version. Check the input and annotation schemas in Templates. The new version is a draft.

## templates.edit

Edit template draft. Choose an editable template draft and review its fields and layout.

## datasets.folder

Create dataset folder. Check the workspace, name, description and template.

## datasets.rename

Edit dataset folder. Review the parent folder and inherited grants in Datasets. Workspace administrator required.

## datasets.move

Move dataset folder. Review the parent folder and inherited grants in Datasets. Workspace administrator required.

## datasets.edit

Edit dataset. Verify the folder, version and sample in Datasets. Use the latest draft.

## datasets.derive

Derive dataset draft. Verify the folder, version and sample in Datasets. Use the latest draft.

## datasets.review

Review dataset draft. Verify the folder, version and sample in Datasets. Use the latest draft.

## datasets.save

Save sample draft. Verify the folder, version and sample in Datasets. Use the latest draft.

## runners.derive

Create Runner version. Check the template and DAG in Runners before saving a new draft.

## runners.update

Edit Runner version. Check the selected DAG draft and template. Published versions are immutable.

## runners.version

Create model version. Review the version label and source in Models. Do not enter credentials.
