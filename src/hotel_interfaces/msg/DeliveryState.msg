# What the robot is doing now. Latched, and repeated twice a second.
string DOCKED=DOCKED
string WAITING_FOR_LOAD=WAITING_FOR_LOAD
string UNDOCKING=UNDOCKING
string TRAVELLING=TRAVELLING
string VERIFYING=VERIFYING
string WAITING_FOR_PICKUP=WAITING_FOR_PICKUP
string RETURNING=RETURNING
string DOCKING=DOCKING
string NEEDS_HELP=NEEDS_HELP

builtin_interfaces/Time stamp
string state
string order_id               # empty when there is no order
uint16 room                   # 0 when there is no room
float32 distance_remaining    # metres still to drive
float32 eta                   # seconds until arrival
float32 pickup_seconds_left   # counts down while waiting for the guest
string detail                 # one plain sentence for staff
