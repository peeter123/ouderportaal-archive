# portal-session Specification

## Purpose

Gets, stores and renews a parent's session per provider, without the tool ever handling the portal password.

## Requirements

### Requirement: Login in a browser window
`login <provider>` SHALL open a Chromium browser window with a temporary profile on the portal of that provider, and
SHALL store the refresh token after the user has logged in there.

#### Scenario: Successful login
- **WHEN** the browser reports a refresh cookie for the host of the provider
- **THEN** the token is stored for that provider, the window closes and the tool reports until when the session is valid

#### Scenario: Cookie of another host
- **WHEN** the browser reports a cookie with the same name for another host
- **THEN** the tool ignores it and keeps waiting

#### Scenario: Token not accepted
- **WHEN** the portal refuses the token at the first refresh
- **THEN** the tool ends with an error that asks the user to log in again

### Requirement: Unfinished login
The tool SHALL wait at most five minutes for the login, and an unfinished login SHALL leave a stored token unchanged.

#### Scenario: Window closed
- **WHEN** the user closes the window before logging in
- **THEN** the tool reports that the login was not finished, ends with an error and leaves the stored token unchanged

#### Scenario: Time limit
- **WHEN** no refresh cookie appears within five minutes
- **THEN** the tool closes the window, reports that the login took too long and leaves the stored token unchanged

### Requirement: Private browser control
The tool SHALL control the login window without opening a network port, so that no other program can connect to it.

#### Scenario: Browser start
- **WHEN** the tool starts the browser for a login
- **THEN** the browser is started with a private pipe and without a debugging port

### Requirement: Temporary profile is deleted
The tool SHALL delete the temporary browser profile after every login attempt.

#### Scenario: After success or failure
- **WHEN** a login attempt ends, with or without a token
- **THEN** the profile folder no longer exists

#### Scenario: Interrupted cleanup
- **WHEN** the user presses Ctrl+C during the login and again during the cleanup
- **THEN** the browser is stopped, and the profile is deleted or its path is reported

#### Scenario: Deletion fails
- **WHEN** the profile folder cannot be deleted
- **THEN** the tool reports its path, so the user can delete it

### Requirement: Paste as fallback
The tool SHALL accept a pasted refresh token with `login <provider> --paste`, and SHALL offer the same when no Chromium
browser is found. `--from-file` SHALL keep working.

#### Scenario: Paste option
- **WHEN** the user runs `login` with `--paste`
- **THEN** no browser opens and the tool asks for the token without showing it

#### Scenario: No browser
- **WHEN** no Chromium browser is found
- **THEN** the tool says so and asks for the token

#### Scenario: Token from a file
- **WHEN** the user runs `login` with `--from-file`
- **THEN** the token is read from that file and no browser opens

### Requirement: Ended session
The tool SHALL ask the user to log in again when the portal no longer accepts the stored session.

#### Scenario: Refresh refused
- **WHEN** the portal answers a token refresh with HTTP 400, 401 or 403
- **THEN** the tool reports that the session has ended and names the login command for that provider

### Requirement: Independent providers
`fetch` SHALL continue with the other providers when one provider cannot be read, and SHALL end with an error in that
case.

#### Scenario: Ended session of the first provider
- **WHEN** the session of the first of two providers has ended
- **THEN** the tool reports it, fetches the second provider and ends with an error

#### Scenario: Unexpected answer
- **WHEN** the first of two portals gives an answer that is not JSON or does not have the expected lists and objects
- **THEN** the tool reports it, fetches the second provider and ends with an error

#### Scenario: Write error
- **WHEN** a photo cannot be written to the archive, and the list of files can still be written
- **THEN** the run stops with an error, and the next run completes the archive without downloading stored photos again

### Requirement: Token destination
The tool SHALL send a token only to the portal it belongs to, and SHALL never show or log a token.

#### Scenario: Media download
- **WHEN** a photo is downloaded from the media host
- **THEN** the request contains no token

#### Scenario: Login output
- **WHEN** a login ends, with or without success
- **THEN** the output does not contain the token
