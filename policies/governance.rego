package centaurion.restore
import rego.v1
default allow := false
allow if {
    input.signature_verified == true
    input.authorization_verified == true
    input.schema_valid == true
    input.approval_valid == true
    input.replay_detected == false
}
