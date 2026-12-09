# Task Patterns Reference

Patterns for the Phase 3 task list. Group work around outcomes with clear
dependencies and verifiable boundaries, using the repository's real components.

## Task Granularity

### Too Coarse (Bad)
```
- Implement authentication system
```

### Too Fine (Bad)
```
- Create User class
- Add email field to User class
- Add password field to User class
- Add validation for email field
```

### Just Right (Good)
```
- Create User model with email and password fields
- Implement password hashing and validation
- Create login endpoint with JWT token generation
- Add authentication middleware
- Write tests for auth flow
```

## Dependency Ordering

Order tasks by dependencies, and mark which ones are independent — those are
the ones that can be owned by separate implementers in parallel:

```
1. [Independent] Create database schema
2. [Independent] Define TypeScript interfaces
3. [Depends on 1,2] Implement data access layer
4. [Depends on 3] Build service layer
5. [Depends on 4] Create API endpoints
6. [Depends on 5] Add authentication checks
```

Shared state, interfaces, and migrations usually need one owner or an ordered
integration step rather than parallel edits.

## Example: User Authentication Feature

Setup, core implementation, integration, and testing are the usual groups;
documentation tasks only when explicitly needed.

```
## Setup
- [ ] Add bcrypt and jsonwebtoken dependencies
- [ ] Create auth/ directory structure

## Core Implementation
- [ ] Create User model with password hashing
- [ ] Implement UserRepository with CRUD operations
- [ ] Create AuthService with login/register logic
- [ ] Build POST /auth/register endpoint
- [ ] Build POST /auth/login endpoint
- [ ] Implement JWT middleware for protected routes

## Integration
- [ ] Add auth middleware to existing protected routes
- [ ] Update user creation flow to use new auth

## Testing
- [ ] Write unit tests for AuthService
- [ ] Write integration tests for auth endpoints
- [ ] Test token refresh flow
```

A task that hits a blocker stays `in_progress`; add a new task for the blocker.

## Complexity Estimation

Tag tasks with complexity from the scope assessment:

| Complexity | Time Estimate | Characteristics |
|------------|---------------|-----------------|
| Low | 5-15 min | Single file, clear pattern |
| Medium | 15-30 min | Multiple files, some decisions |
| High | 30-60 min | Complex logic, research needed |

## When to Re-plan

Revise the task list when evidence changes the plan:

1. **Unexpected complexity** — a task is far larger than its tag suggested
2. **Blocker discovered** — a dependency on unfinished work
3. **Scope change** — the user adds new requirements
4. **Technical pivot** — the chosen approach does not work

Consult Codex about the revision only when the new problem itself is worth a
consult (for example, a pivot that reshapes a seam other code depends on);
elapsed time alone is not a reason. A change of scope or approach that the user
approved in the plan goes back to the user.
